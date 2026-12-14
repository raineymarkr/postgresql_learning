"""Tool catalog and lending for the single-group pilot."""

import re

from psycopg import errors

from db import get_connection


class ToolUnavailable(ValueError):
    """An open checkout or damage hold blocks a new loan."""


def register_tool(tag: str, name: str, storage_location: str, instructions: str) -> None:
    tag = tag.strip().upper()
    name, storage_location, instructions = (value.strip() for value in (name, storage_location, instructions))
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{0,29}", tag):
        raise ValueError("Use up to 30 letters, numbers or hyphens for the tool tag.")
    if not 1 <= len(name) <= 120 or not 1 <= len(storage_location) <= 200:
        raise ValueError("Enter a tool name (up to 120 characters) and storage location (up to 200).")
    if len(instructions) > 2000:
        raise ValueError("Keep instructions to 2,000 characters or fewer.")
    try:
        with get_connection() as conn:
            conn.execute(
                "INSERT INTO sandbox.tools (tag, name, storage_location, instructions) VALUES (%s, %s, %s, %s)",
                (tag, name, storage_location, instructions or None),
            )
    except errors.UniqueViolation as exc:
        if exc.diag.constraint_name == "tools_tag_key":
            raise ValueError("A tool with that tag already exists.") from exc
        raise


def catalog(username: str, *, steward: bool, query: str) -> list[dict]:
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT t.id, t.tag, t.name, t.storage_location, t.instructions,
                   l.id IS NOT NULL AND l.returned_at IS NULL AS checked_out,
                   l.damage_note IS NOT NULL AS under_review,
                   COALESCE(l.borrowed_by = %(username)s AND l.returned_at IS NULL, FALSE) AS borrowed_by_you,
                   CASE WHEN %(steward)s AND l.returned_at IS NULL THEN l.borrowed_by END AS borrower,
                   CASE WHEN l.returned_at IS NULL AND (%(steward)s OR l.borrowed_by = %(username)s)
                        THEN l.id END AS return_loan_id,
                   CASE WHEN %(steward)s THEN l.damage_note END AS damage_note,
                   CASE WHEN %(steward)s AND l.damage_note IS NOT NULL THEN l.id END AS review_loan_id
            FROM sandbox.tools t
            LEFT JOIN sandbox.tool_loans l ON l.tool_id = t.id
                AND (l.returned_at IS NULL OR (l.damage_note IS NOT NULL AND l.reviewed_at IS NULL))
            WHERE strpos(lower(concat_ws(' ', t.tag, t.name, t.storage_location)), lower(%(query)s)) > 0
            ORDER BY t.name, t.tag
            """,
            {"username": username, "steward": steward, "query": query},
        ).fetchall()


def checkout_tool(tool_id: int, username: str) -> None:
    try:
        with get_connection() as conn:
            conn.execute(
                "INSERT INTO sandbox.tool_loans (tool_id, borrowed_by) VALUES (%s, %s)",
                (tool_id, username),
            )
    except errors.UniqueViolation as exc:
        if exc.diag.constraint_name == "tool_loans_one_blocking_per_tool":
            raise ToolUnavailable("This tool is checked out or waiting for a steward to review damage.") from exc
        raise


def return_tool(loan_id: int, username: str, *, steward: bool, damage_note: str = "") -> bool:
    damage_note = damage_note.strip()
    if len(damage_note) > 1000:
        raise ValueError("Keep damage notes to 1,000 characters or fewer.")
    with get_connection() as conn:
        returned = conn.execute(
            """
            UPDATE sandbox.tool_loans
            SET returned_at = clock_timestamp(), returned_by = %s, damage_note = %s
            WHERE id = %s AND returned_at IS NULL AND (%s OR borrowed_by = %s)
            """,
            (username, damage_note or None, loan_id, steward, username),
        )
        return returned.rowcount == 1


def clear_damage_hold(loan_id: int, username: str, review_note: str) -> bool:
    review_note = review_note.strip()
    if not 1 <= len(review_note) <= 1000:
        raise ValueError("Describe what you checked in 1–1,000 characters.")
    with get_connection() as conn:
        reviewed = conn.execute(
            """
            UPDATE sandbox.tool_loans
            SET reviewed_at = clock_timestamp(), reviewed_by = %s, review_note = %s
            WHERE id = %s AND damage_note IS NOT NULL AND reviewed_at IS NULL
            """,
            (username, review_note, loan_id),
        )
        return reviewed.rowcount == 1
