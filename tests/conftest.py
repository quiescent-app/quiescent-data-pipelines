"""A throwaway Postgres holding the app's real migrations and our analytics schema."""

import uuid

import psycopg
import pytest
from app_data import OWNER, READER_PASSWORD, SERVER, create_app_database


@pytest.fixture(scope="session")
def template():
    """Migrate one database; each test then clones it."""
    create_app_database("app_template")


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
