"""A throwaway Postgres holding the app's real migrations and our analytics schema."""

import json
import os
import uuid
from pathlib import Path

import psycopg
import pytest

ROOT = Path(__file__).parent.parent
APP = Path(os.environ.get("QUIESCENT_APP_DIR", ROOT.parent / "quiescent"))
MIGRATIONS = APP / "apps/web/api/drizzle"

SERVER = {"host": "localhost", "port": os.environ.get("TEST_PGPORT", "5432")}
OWNER = {**SERVER, "user": "postgres", "password": "postgres"}
READER_PASSWORD = "reader-password-for-tests"


@pytest.fixture(scope="session")
def template():
    """Migrate one database; each test then clones it."""
    with psycopg.connect(**OWNER, dbname="postgres", autocommit=True) as server:
        server.execute("drop database if exists app_template")
        server.execute("create database app_template")
    with psycopg.connect(**OWNER, dbname="app_template", autocommit=True) as db:
        journal = json.loads((MIGRATIONS / "meta/_journal.json").read_text())
        for entry in journal["entries"]:
            db.execute((MIGRATIONS / f"{entry['tag']}.sql").read_text())
        db.execute((ROOT / "sql/analytics_schema.sql").read_text())
        db.execute(f"alter role quiescent_reader password '{READER_PASSWORD}'")


@pytest.fixture
def owner(template, monkeypatch, tmp_path):
    """The app database as its owner; the pipeline's own login is in the environment."""
    name = f"test_{uuid.uuid4().hex}"
    with psycopg.connect(**OWNER, dbname="postgres", autocommit=True) as server:
        server.execute(f"create database {name} template app_template")
        for key, value in {
            "PGHOST": SERVER["host"],
            "PGPORT": SERVER["port"],
            "PGDATABASE": name,
            "PGUSER": "quiescent_reader",
            "PGPASSWORD": READER_PASSWORD,
            "QUIESCENT_RAW": str(tmp_path / "raw"),
        }.items():
            monkeypatch.setenv(key, value)
        monkeypatch.delenv("CI", raising=False)
        with psycopg.connect(**OWNER, dbname=name, autocommit=True) as db:
            yield db
        server.execute(f"drop database {name} with (force)")


@pytest.fixture
def reader(owner):
    """The same database through the pipeline's login."""
    with psycopg.connect(
        **SERVER,
        dbname=owner.info.dbname,
        user="quiescent_reader",
        password=READER_PASSWORD,
        autocommit=True,
    ) as db:
        yield db
