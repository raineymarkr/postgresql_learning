"""An opt-in, member-only directory of skills people want to share."""

from db import get_connection


def list_entries(username: str, query: str) -> list[dict]:
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT id, owner, skill, description, listed, owner = %(user)s AS mine
            FROM sandbox.skill_share_entries
            WHERE (listed OR owner = %(user)s)
              AND (owner = %(user)s OR strpos(lower(concat_ws(' ', skill, description)), lower(%(query)s)) > 0)
            ORDER BY owner = %(user)s DESC, lower(skill), owner, id
            """,
            {"user": username, "query": query},
        ).fetchall()


def save_entry(username: str, skill: str, description: str) -> None:
    skill, description = skill.strip(), description.strip()
    if not 1 <= len(skill) <= 120 or len(description) > 1000:
        raise ValueError("Enter a skill name of up to 120 characters and a note of up to 1,000.")
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO sandbox.skill_share_entries (owner, skill, description) VALUES (%s, %s, %s)
            ON CONFLICT (owner, lower(skill)) DO UPDATE SET description = EXCLUDED.description, listed = TRUE
            """,
            (username, skill, description or None),
        )


def hide_entry(entry_id: int, username: str) -> bool:
    with get_connection() as conn:
        return conn.execute(
            "UPDATE sandbox.skill_share_entries SET listed = FALSE WHERE id = %s AND owner = %s AND listed",
            (entry_id, username),
        ).rowcount == 1
