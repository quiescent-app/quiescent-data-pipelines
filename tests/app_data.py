"""Rows as the app writes them. SECRET marks every value that must stay in Neon."""

SECRET = "SECRET"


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
