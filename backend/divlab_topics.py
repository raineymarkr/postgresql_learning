"""Explicit notification vocabulary; never derives topics from profiles."""

from db import get_connection


def list_topics():
    with get_connection() as conn:
        return conn.execute("SELECT id, kind, name FROM sandbox.divlab_topics ORDER BY kind DESC, lower(name)").fetchall()


def add_topic(kind, name):
    name = name.strip()
    if kind not in {"skill", "area"} or not 1 <= len(name) <= 60 or "\0" in name:
        raise ValueError("Choose skill or service area and enter a name of up to 60 characters.")
    with get_connection() as conn:
        if not conn.execute(
            "INSERT INTO sandbox.divlab_topics (kind, name) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (kind, name),
        ).rowcount:
            raise ValueError("That topic already exists.")


def validate_topics(conn, values, limit):
    values = set(values)
    if len(values) > limit or any(
        not v.isascii() or not v.isdecimal() or len(v) > 10 or not 1 <= int(v) <= 2147483647
        for v in values
    ):
        raise ValueError(f"Choose up to {limit} skills and service areas from the list.")
    ids = sorted({int(v) for v in values})
    if ids and conn.execute(
        "SELECT count(*) AS total FROM sandbox.divlab_topics WHERE id = ANY(%s)", (ids,),
    ).fetchone()["total"] != len(ids):
        raise ValueError("Choose skills and service areas from the list.")
    return ids
