"""The app's database, and rows as the app writes them.

SECRET marks every value that must stay in Neon.
"""

import json
import os
from pathlib import Path

import psycopg

ROOT = Path(__file__).parent.parent
APP = Path(os.environ.get("QUIESCENT_APP_DIR", ROOT.parent / "quiescent"))
MIGRATIONS = APP / "apps/web/api/drizzle"

SERVER = {"host": "localhost", "port": os.environ.get("TEST_PGPORT", "5432")}
OWNER = {**SERVER, "user": "postgres", "password": "postgres"}
READER_PASSWORD = "reader-password-for-tests"

SECRET = "SECRET"


def pipeline_login(database):
    return {
        "PGHOST": SERVER["host"],
        "PGPORT": SERVER["port"],
        "PGDATABASE": database,
        "PGUSER": "quiescent_reader",
        "PGPASSWORD": READER_PASSWORD,
    }


def create_app_database(name):
    """The app's tables, our analytics schema, and a password for the pipeline."""
    with psycopg.connect(**OWNER, dbname="postgres", autocommit=True) as server:
        server.execute(f"drop database if exists {name}")
        server.execute(f"create database {name}")
    with psycopg.connect(**OWNER, dbname=name, autocommit=True) as db:
        journal = json.loads((MIGRATIONS / "meta/_journal.json").read_text())
        for entry in journal["entries"]:
            db.execute((MIGRATIONS / f"{entry['tag']}.sql").read_text())
        db.execute((ROOT / "sql/analytics_schema.sql").read_text())
        db.execute(f"alter role quiescent_reader password '{READER_PASSWORD}'")


def add_user(db, name="ann", created="2026-12-01"):
    return db.execute(
        "insert into users (email, display_name, password, created_at)"
        " values (%s, %s, %s, %s) returning id",
        (f"{name}@{SECRET}.example", f"{SECRET} {name}", f"{SECRET}-hash", created),
    ).fetchone()[0]


def add_article(db, user, slug="a", created="2026-12-01", content=None, url=None):
    return db.execute(
        "insert into reader_resources"
        " (user_id, source_type, url, title, source_domain, content, created_at)"
        " values (%s, 'url', %s, %s, 'news.example', %s, %s) returning id",
        (
            user,
            url or f"https://news.example/{SECRET}/{slug}",
            f"{SECRET} title",
            content or f"<p>{SECRET} body</p>",
            created,
        ),
    ).fetchone()[0]


def add_visit(db, user, article, created="2026-12-01", updated=None, progress=40):
    return db.execute(
        "insert into reader_sessions"
        " (user_id, resource_id, progress, created_at, updated_at)"
        " values (%s, %s, %s, %s, %s) returning id",
        (user, article, progress, created, updated or created),
    ).fetchone()[0]


def add_annotation(db, user, article, note=None, created="2026-12-01"):
    return db.execute(
        "insert into reader_annotations (user_id, resource_id, kind, quote, note,"
        " start_offset, end_offset, created_at)"
        " values (%s, %s, %s, %s, %s, 10, 25, %s) returning id",
        (user, article, "note" if note else "highlight", SECRET, note, created),
    ).fetchone()[0]
