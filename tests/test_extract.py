"""python -m pipelines, end to end against Postgres."""

from datetime import date

import duckdb
import pytest
from app_data import SECRET, add_annotation, add_article, add_user, add_visit

from pipelines.__main__ import TABLES, main


@pytest.fixture
def raw(owner, tmp_path):
    return tmp_path / "raw"


def rows(raw, table):
    result = duckdb.sql(f"from '{raw}/{table}.parquet'")
    return [dict(zip(result.columns, row)) for row in result.fetchall()]


def one_of_each(owner, name="ann"):
    user = add_user(owner, name)
    article = add_article(owner, user)
    add_visit(owner, user, article)
    add_annotation(owner, user, article, note=SECRET)
    return user, article


def test_no_reader_text_reaches_the_files(owner, raw):
    one_of_each(owner)
    main([])
    for table in TABLES:
        (row,) = rows(raw, table)
        assert SECRET not in str(row)


def test_deleted_article_stays_with_its_visits_and_annotations(owner, raw):
    _, article = one_of_each(owner)
    main([])
    owner.execute("delete from reader_resources where id = %s", (article,))
    main([])
    for table in ("reader_resources", "reader_sessions", "reader_annotations"):
        (row,) = rows(raw, table)
        assert row["deleted_on"] is not None, table


def test_deletion_keeps_its_first_date(owner, raw):
    _, article = one_of_each(owner)
    main([])
    owner.execute("delete from reader_resources where id = %s", (article,))
    main([])
    path = raw / "reader_resources.parquet"
    duckdb.sql(
        f"copy (select * replace (date '2026-01-01' as deleted_on) from '{path}')"
        f" to '{path}.earlier' (format parquet)"
    )
    (raw / "reader_resources.parquet.earlier").replace(path)
    main([])
    (row,) = rows(raw, "reader_resources")
    assert row["deleted_on"] == date(2026, 1, 1)


def test_row_that_comes_back_loses_the_mark(owner, raw):
    user, article = one_of_each(owner)
    main([])
    (gone,) = owner.execute("delete from reader_annotations returning id").fetchone()
    main([])
    add_annotation(owner, user, article)
    owner.execute("update reader_annotations set id = %s", (gone,))
    main([])
    (row,) = rows(raw, "reader_annotations")
    assert row["id"] == gone and row["deleted_on"] is None


def test_closed_account_is_removed_everywhere(owner, raw):
    for n in range(5):
        one_of_each(owner, f"stays{n}")
    closed, _ = one_of_each(owner, "closed")
    main([])
    owner.execute("delete from users where id = %s", (closed,))
    main([])
    assert closed not in [row["id"] for row in rows(raw, "users")]
    for table in ("reader_resources", "reader_sessions", "reader_annotations"):
        kept = rows(raw, table)
        assert len(kept) == 5 and closed not in [row["user_id"] for row in kept]


def test_empty_users_stops_the_run(owner, raw):
    with pytest.raises(SystemExit, match="users"):
        main([])
    assert not list(raw.glob("*"))


def test_sudden_drop_stops_the_run_unless_forced(owner, raw):
    for n in range(5):
        add_user(owner, f"user{n}")
    main([])
    owner.execute("delete from users where id in (select id from users limit 2)")
    with pytest.raises(SystemExit, match="--force"):
        main([])
    assert len(rows(raw, "users")) == 5
    main(["--force"])
    assert len(rows(raw, "users")) == 3


def test_another_database_stops_the_run(owner, raw):
    for n in range(5):
        add_user(owner, f"user{n}")
    main([])
    before = rows(raw, "users")
    owner.execute("delete from users")
    for n in range(5):
        add_user(owner, f"stranger{n}")
    with pytest.raises(SystemExit, match="--force"):
        main([])
    assert rows(raw, "users") == before


def active_days(raw):
    (row,) = rows(raw, "reader_sessions")
    return row["active_days"]


def test_visit_read_on_later_keeps_every_active_day(owner, raw):
    user = add_user(owner)
    article = add_article(owner, user)
    # Late in the UTC day, so a laptop east of Greenwich must not shift it.
    add_visit(owner, user, article, created="2026-12-01 23:30+00", progress=10)
    main([])
    for day, progress in (("2026-12-08", 20), ("2026-12-15", 30)):
        owner.execute(
            "update reader_sessions set updated_at = %s, progress = %s", (day, progress)
        )
        main([])
    assert active_days(raw) == [
        date(2026, 12, 1),
        date(2026, 12, 8),
        date(2026, 12, 15),
    ]


def test_closing_a_forgotten_tab_is_not_an_active_day(owner, raw):
    user = add_user(owner)
    add_visit(owner, user, add_article(owner, user), created="2026-12-01")
    main([])
    owner.execute(
        "update reader_sessions set updated_at = '2026-12-02', ended_at = '2026-12-02'"
    )
    main([])
    assert active_days(raw) == [date(2026, 12, 1)]


def test_reading_past_midnight_is_one_active_day(owner, raw):
    user = add_user(owner)
    article = add_article(owner, user)
    add_visit(owner, user, article, "2026-12-01 23:50+00", "2026-12-02 00:10+00")
    main([])
    assert active_days(raw) == [date(2026, 12, 1)]


def test_unreadable_previous_file_stops_the_run(owner, raw):
    one_of_each(owner)
    main([])
    broken = raw / "reader_resources.parquet"
    broken.write_bytes(b"not parquet")
    with pytest.raises(SystemExit):
        main([])
    assert broken.read_bytes() == b"not parquet"


def test_missing_previous_file_stops_the_run_unless_forced(owner, raw):
    one_of_each(owner)
    main([])
    (raw / "reader_sessions.parquet").unlink()
    with pytest.raises(SystemExit, match="reader_sessions"):
        main([])
    assert not (raw / "reader_sessions.parquet").exists()
    main(["--force"])
    assert len(rows(raw, "reader_sessions")) == 1


def test_column_added_only_in_the_database_stays_there(owner, raw):
    add_user(owner)
    owner.execute(
        "drop function analytics.users();"
        " create function analytics.users() returns table"
        " (id uuid, created_at timestamptz, is_internal boolean, email text)"
        " language sql security definer set search_path = ''"
        " as 'select id, created_at, false, email from public.users'"
    )
    main([])
    (row,) = rows(raw, "users")
    assert list(row) == ["id", "created_at", "is_internal"]


def test_app_can_drop_a_column_the_extract_uses(owner, raw):
    one_of_each(owner)
    main([])
    before = {path.name: path.read_bytes() for path in raw.iterdir()}
    owner.execute("alter table reader_resources drop column content")
    with pytest.raises(SystemExit, match="content does not exist"):
        main([])
    assert {path.name: path.read_bytes() for path in raw.iterdir()} == before


def test_failed_login_does_not_print_the_password(owner, raw, monkeypatch, capfd):
    monkeypatch.setenv("PGPASSWORD", "wrong-password")
    with pytest.raises(SystemExit) as stopped:
        main([])
    printed = str(stopped.value) + "".join(capfd.readouterr())
    assert "authentication failed" in printed and "wrong-password" not in printed


def test_public_log_names_tables_without_counts(owner, raw, monkeypatch, capsys):
    monkeypatch.setenv("CI", "true")
    for n in range(7):
        add_user(owner, f"user{n}")
    main([])
    log = capsys.readouterr().out
    assert all(table in log for table in TABLES)
    assert not any(character.isdigit() for character in log)
