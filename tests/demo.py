"""Send made-up readers through the app's tables and the real extract, for `make demo`.

The rows come from quiescent-dbt's data/sample/ and end up there again, now written
by the extract. Only that folder makes the dashboard say "Sample data".
"""

import os
import subprocess
import sys

import duckdb
from app_data import OWNER, READER_PASSWORD, ROOT, SERVER, create_app_database

SAMPLE = ROOT.parent / "quiescent-dbt/data/sample"

# What happens in the app before each nightly run. One run is not enough: the files
# also remember what the app forgets, and only a second run can show that.
NIGHTS = {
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
    "some go on with an open article on a later day": """
        update app.reader_sessions as visit set progress = later.progress
        from reader_sessions as later
        where later.id = visit.id and len(later.active_days) > 1;
        """,
    "some delete an article, but the files keep it": """
        delete from app.reader_resources
        where id in (select id from reader_resources where deleted_on is not null);
        """,
}


def extract() -> None:
    """The nightly job's own command and login. It never sees a .env file."""
    login = {
        "PGHOST": SERVER["host"],
        "PGPORT": SERVER["port"],
        "PGDATABASE": "app_demo",
        "PGUSER": "quiescent_reader",
        "PGPASSWORD": READER_PASSWORD,
        "QUIESCENT_RAW": str(SAMPLE),
    }
    subprocess.run(
        [sys.executable, "-m", "pipelines"],
        cwd=ROOT,
        env={**os.environ, **login},
        check=True,
    )


def main() -> None:
    con = duckdb.connect()
    for file in SAMPLE.glob("*.parquet"):
        con.execute(f"create table {file.stem} as from '{file}'")
        file.unlink()  # or the extract takes it for the file of the night before

    create_app_database("app_demo")
    owner = " ".join(f"{key}={value}" for key, value in OWNER.items())
    con.execute(f"attach '{owner} dbname=app_demo' as app (type postgres)")
    for number, (story, changes) in enumerate(NIGHTS.items(), start=1):
        print(f"\nNight {number}: {story}", flush=True)
        con.execute(changes)
        extract()

    print("""
The real extract has written the made-up readers to ../quiescent-dbt/data/sample.
Follow them to the dashboard:

  cd ../quiescent-dbt
  make build QUIESCENT_RAW=data/sample
  cd ../quiescent-dashboard
  QUIESCENT_METRICS=../quiescent-dbt/data/metrics.json make dashboard""")


if __name__ == "__main__":
    main()
