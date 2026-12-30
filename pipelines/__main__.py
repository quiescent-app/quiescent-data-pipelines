"""Copy usage data from Quiescent's Neon database, one Parquet file per table.

    python -m pipelines            # writes data/raw/, or $QUIESCENT_RAW
    python -m pipelines --force    # accept missing accounts or a missing file

The files hold more than the database does. Rows the app has deleted stay in
them, so each run merges the database into the files of the run before.
"""

import argparse
import os
import sys
from pathlib import Path

import duckdb

# All that may leave the database. A column the database offers but this list does
# not name stays behind.
TABLES = {
    "users": "id, created_at, is_internal",
    "reader_resources": (
        "id, user_id, source_type, source_domain, status, word_count,"
        " is_welcome_guide, created_at"
    ),
    "reader_sessions": (
        "id, user_id, resource_id, initial_progress, progress, created_at,"
        " updated_at, ended_at"
    ),
    "reader_annotations": (
        "id, user_id, resource_id, kind, highlight_length, note_length, created_at"
    ),
}

# Accounts rarely close. If more are missing, this is more likely a bad read or
# the wrong database, and accepting it erases the history of all of them.
MAX_MISSING = 0.2


def connect(raw: str) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("set timezone = 'UTC'")
    if raw.startswith("s3://"):
        con.execute(
            "create secret (type s3, provider credential_chain, chain 'env',"
            f" region '{os.environ['AWS_REGION']}')"
        )
    return con


def read_database(con: duckdb.DuckDBPyConnection) -> None:
    """Load every table as new_<table>."""
    # The host and password come from libpq's PG* variables. DuckDB prints a
    # connection string in its errors, and the daily job's log is public.
    con.execute("attach '' as neon (type postgres, read_only)")
    con.execute("begin")  # so the four tables describe the same moment
    for table, columns in TABLES.items():
        con.execute(
            f"create table new_{table} as"
            f" from postgres_query('neon', 'select {columns} from analytics.{table}()')"
        )
    con.execute("commit")
    con.execute("detach neon")

    # The app continues an unfinished visit in the same row and keeps only its
    # latest time, so the files collect the days the reader was on it.
    con.execute("alter table new_reader_sessions add column active_days date[]")
    con.execute("update new_reader_sessions set active_days = [created_at::date]")


def read_previous_files(con: duckdb.DuckDBPyConnection, raw: str, force: bool) -> None:
    """Load the last run's files as old_<table>, or empty tables on a first run."""
    # Only a listing proves that a file is missing. Any other failure to read
    # one must stop the run: deleted rows exist nowhere else.
    listing = con.execute("select file from glob(?)", [f"{raw}/*.parquet"]).fetchall()
    found = {file.rsplit("/", 1)[-1] for (file,) in listing}
    missing = [table for table in TABLES if f"{table}.parquet" not in found]
    if 0 < len(missing) < len(TABLES) and not force:
        sys.exit(
            f"The last run left no file for {', '.join(missing)}. Nothing was written."
            " Restore it, or run again with --force if the table is new."
        )
    for table in TABLES:
        if table in missing:
            source = f"select *, null::date as deleted_on from new_{table} limit 0"
        else:
            source = f"from '{raw}/{table}.parquet'"
        con.execute(f"create table old_{table} as {source}")


def check_accounts(con: duckdb.DuckDBPyConnection) -> None:
    new, old, missing = con.execute("""
        select
            (select count(*) from new_users),
            (select count(*) from old_users),
            (select count(*) from old_users where id not in (select id from new_users))
        """).fetchone()
    if new == 0 or missing > old * MAX_MISSING:
        sys.exit(
            f"users is empty, or lacks more than {MAX_MISSING:.0%} of the last run's"
            " accounts. Nothing was written. If they really closed, run again with"
            " --force."
        )


def merge(con: duckdb.DuckDBPyConnection) -> None:
    """Build out_<table>: the database as it is now, plus the rows it deleted."""
    con.execute("create table out_users as from new_users")
    # Closing a forgotten tab also changes updated_at. A later day only counts
    # if the reading position moved since the last run.
    con.execute("""
        update new_reader_sessions as new
        set active_days = case
            when new.progress = old.progress then old.active_days
            else list_sort(list_distinct(old.active_days || [new.updated_at::date]))
          end
        from old_reader_sessions as old
        where old.id = new.id
        """)
    for table in list(TABLES)[1:]:
        con.execute(f"""
            create table out_{table} as
            select *, null::date as deleted_on from new_{table}
            union all by name
            select * replace (coalesce(deleted_on, current_date) as deleted_on)
            from old_{table}
            where id not in (select id from new_{table})
              -- A closed account takes its history along, as the privacy page promises.
              and user_id in (select id from new_users)
            """)


def write(con: duckdb.DuckDBPyConnection, raw: str) -> None:
    if not raw.startswith("s3://"):
        Path(raw).mkdir(parents=True, exist_ok=True)
    for table in TABLES:
        (rows,) = con.execute(
            f"copy out_{table} to '{raw}/{table}.parquet'"
            " (format parquet, compression zstd)"
        ).fetchone()
        # Row counts are growth figures, so they stay out of the public log.
        print(
            f"{table}: written" + ("" if os.environ.get("CI") else f", {rows:,} rows")
        )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m pipelines")
    parser.add_argument(
        "--force",
        action="store_true",
        help="accept many closed accounts, or a table without a previous file",
    )
    args = parser.parse_args(argv)

    raw = (os.environ.get("QUIESCENT_RAW") or "data/raw").rstrip("/")
    try:
        con = connect(raw)
        read_database(con)
        read_previous_files(con, raw, args.force)
        if not args.force:
            check_accounts(con)
        merge(con)
        write(con, raw)
    except duckdb.Error as error:
        sys.exit(f"extract failed: {error}")


if __name__ == "__main__":
    main()
