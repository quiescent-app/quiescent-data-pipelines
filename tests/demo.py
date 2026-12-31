"""Send made-up readers through the app's tables and the real extract, for `make demo`.

The rows come from quiescent-dbt's data/sample/ and end up there again, now written
by the extract. Only that folder makes the dashboard say "Sample data".
"""

import os
import subprocess
import sys

import duckdb
from app_data import OWNER, ROOT, create_app_database, pipeline_login

SAMPLE = ROOT.parent / "quiescent-dbt/data/sample"

# What happens in the app before each daily run. One run is not enough: the files
# also remember what the app forgets, and only a later run can show that.
DAYS = {
    # What the extract never copies gets a filler: addresses, names, titles, text.
    "readers save, open and annotate articles": """
        insert into app.users (id, email, display_name, password, created_at)
        select id, id || '@readers.example', 'Made-up reader', 'none', created_at
        from users;

        insert into app.analytics.internal_users
        select id from users where is_internal;

        insert into app.reader_resources (
          id, user_id, source_type, url, title, content, source_domain, status,
          created_at
        )
        select
          id, user_id, source_type,
          case when is_welcome_guide then 'https://quiescent.app/welcome-guide'
            else 'https://' || source_domain || '/' || id end,
          'Made-up article', repeat('word ', word_count), source_domain, status,
          created_at
        from reader_resources;

        insert into app.reader_sessions (
          id, user_id, resource_id, initial_progress, progress, created_at,
          updated_at, ended_at
        )
        select
          id, user_id, resource_id, initial_progress,
          case when len(active_days) > 1 then 0 else progress end, created_at,
          updated_at, ended_at
        from reader_sessions;

        insert into app.reader_annotations (
          id, user_id, resource_id, kind, quote, note, start_offset, end_offset,
          created_at
        )
        select
          id, user_id, resource_id, kind, 'made-up quote', repeat('x', note_length),
          0, highlight_length, created_at
        from reader_annotations;
        """,
    "some go on with an article they had opened before": """
        update app.reader_sessions as visit set progress = later.progress
        from reader_sessions as later
        where later.id = visit.id and len(later.active_days) > 1;
        """,
    "some delete an article, and the files keep it": """
        delete from app.reader_resources
        where id in (select id from reader_resources where deleted_on is not null);
        """,
}


def extract() -> None:
    """The daily job's own command and login. No .env file, and no PG* variable of
    yours, can send it to another database."""
    env = {key: value for key, value in os.environ.items() if key[:2] != "PG"}
    env |= pipeline_login("app_demo") | {"QUIESCENT_RAW": str(SAMPLE)}
    subprocess.run([sys.executable, "-m", "pipelines"], cwd=ROOT, env=env, check=True)


def main() -> None:
    con = duckdb.connect()
    for file in SAMPLE.glob("*.parquet"):
        con.execute(f"create table {file.stem} as from '{file}'")
        file.unlink()  # or the extract takes it for the file of the run before

    create_app_database("app_demo")
    owner = " ".join(f"{key}={value}" for key, value in OWNER.items())
    con.execute(f"attach '{owner} dbname=app_demo' as app (type postgres)")
    for number, (story, changes) in enumerate(DAYS.items(), start=1):
        con.execute(changes)
        (articles,) = con.execute(
            "select count(*) from app.reader_resources"
        ).fetchone()
        print(f"\nDay {number}: {story}")
        print(f"The app has {articles:,} articles. The extract:", flush=True)
        extract()

    print(f"\nThe files are in {SAMPLE}. What next: docs/getting-started.md")


if __name__ == "__main__":
    main()
