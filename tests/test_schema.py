"""sql/analytics_schema.sql: what the pipeline's login can and cannot read."""

import psycopg
import pytest
from app_data import SECRET, add_annotation, add_article, add_user
from conftest import ROOT

from pipelines.__main__ import TABLES


def test_login_is_refused_on_every_table(owner, reader):
    tables = owner.execute(
        "select format('%I.%I', schemaname, tablename) from pg_tables"
        " where schemaname in ('public', 'analytics')"
    ).fetchall()
    assert ("public.users",) in tables and ("analytics.internal_users",) in tables
    for (table,) in tables:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            reader.execute(f"select * from {table}")


@pytest.mark.parametrize("table", TABLES)
def test_functions_return_only_the_agreed_columns(reader, table):
    result = reader.execute(f"select * from analytics.{table}()")
    assert [column.name for column in result.description] == TABLES[table].split(", ")


def test_other_logins_cannot_call_the_functions(owner):
    owner.execute("create role stranger")
    try:
        owner.execute("grant usage on schema analytics to stranger; set role stranger")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            owner.execute("select * from analytics.users()")
    finally:
        owner.execute("reset role; drop owned by stranger; drop role stranger")


def test_word_count_skips_markup_like_the_app_does(owner, reader):
    user = add_user(owner)
    add_article(owner, user, content="<p>One&nbsp;two</p><p>three <b>four</b></p>")
    count = reader.execute("select word_count from analytics.reader_resources()")
    assert count.fetchall() == [(4,)]


def test_welcome_guide_is_flagged(owner, reader):
    user = add_user(owner)
    guide = add_article(owner, user, url="https://quiescent.app/welcome-guide")
    article = add_article(owner, user)
    flags = reader.execute(
        "select id, is_welcome_guide from analytics.reader_resources()"
    )
    assert dict(flags.fetchall()) == {guide: True, article: False}


def test_team_accounts_are_flagged(owner, reader):
    team, user = add_user(owner, "team"), add_user(owner, "user")
    owner.execute("insert into analytics.internal_users values (%s)", (team,))
    flags = reader.execute("select id, is_internal from analytics.users()")
    assert dict(flags.fetchall()) == {team: True, user: False}


def test_annotations_carry_lengths_instead_of_text(owner, reader):
    user = add_user(owner)
    article = add_article(owner, user)
    add_annotation(owner, user, article)
    add_annotation(owner, user, article, note=SECRET)
    lengths = reader.execute(
        "select kind, highlight_length, note_length from analytics.reader_annotations()"
    )
    assert sorted(lengths.fetchall()) == [("highlight", 15, None), ("note", 15, 6)]


def test_script_can_run_again(owner, reader):
    team = add_user(owner)
    owner.execute("insert into analytics.internal_users values (%s)", (team,))
    owner.execute((ROOT / "sql/analytics_schema.sql").read_text())
    flags = reader.execute("select id, is_internal from analytics.users()")
    assert flags.fetchall() == [(team, True)]
