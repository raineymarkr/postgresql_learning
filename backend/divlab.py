"""Member requests, voluntary offers, and requester-led handoff."""

from datetime import date

from db import get_connection
from communications import notify


WILLINGNESS = {"eager": "Excited to help", "available": "Can help", "backup": "If nobody else can"}


def post_request(username: str, title: str, description: str, area: str, closes_on: date | None) -> None:
    title, description, area = (value.strip() for value in (title, description, area))
    if not 1 <= len(title) <= 120 or not 1 <= len(description) <= 2000 or len(area) > 120:
        raise ValueError("Enter a title and description; keep the area label to 120 characters.")
    with get_connection() as conn:
        if closes_on and closes_on < conn.execute("SELECT CURRENT_DATE AS today").fetchone()["today"]:
            raise ValueError("The last day to offer help cannot be in the past.")
        conn.execute(
            """
            INSERT INTO sandbox.divlab_requests (requester, title, description, area, closes_on)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (username, title, description, area or None, closes_on),
        )


def request_board(username: str) -> list[dict]:
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT r.id, r.requester, r.title, r.description, r.area, r.closes_on, r.report_back,
                   r.requester = %(user)s AS mine,
                   CASE WHEN r.closed_at IS NOT NULL THEN 'Closed'
                        WHEN r.selected_offer_id IS NOT NULL THEN 'Assigned'
                        WHEN r.closes_on < CURRENT_DATE THEN 'Expired'
                        ELSE 'Open' END AS status,
                   COALESCE(o.offers, '[]'::jsonb) AS offers
            FROM sandbox.divlab_requests r
            LEFT JOIN LATERAL (
                SELECT jsonb_agg(jsonb_build_object(
                    'id', v.id, 'volunteer', v.volunteer, 'willingness', v.willingness,
                    'selected', v.id IS NOT DISTINCT FROM r.selected_offer_id
                ) ORDER BY v.id) AS offers
                FROM sandbox.divlab_offers v
                WHERE v.request_id = r.id AND (r.requester = %(user)s OR v.volunteer = %(user)s)
            ) o ON TRUE
            ORDER BY (r.closed_at IS NOT NULL), r.created_at DESC, r.id DESC
            """,
            {"user": username},
        ).fetchall()


def offer_help(request_id: int, username: str, willingness: str) -> bool:
    if willingness not in WILLINGNESS:
        raise ValueError("Choose how willing you are to help.")
    with get_connection() as conn:
        # Serialize offers with assignment and closing so a late offer can't slip in.
        request = conn.execute(
            """
            SELECT id FROM sandbox.divlab_requests
            WHERE id = %s AND requester <> %s AND closed_at IS NULL AND selected_offer_id IS NULL
              AND (closes_on IS NULL OR closes_on >= CURRENT_DATE)
            FOR UPDATE
            """,
            (request_id, username),
        ).fetchone()
        if not request:
            return False
        conn.execute(
            """
            INSERT INTO sandbox.divlab_offers (request_id, volunteer, willingness) VALUES (%s, %s, %s)
            ON CONFLICT (request_id, volunteer) DO UPDATE SET willingness = EXCLUDED.willingness
            """,
            (request_id, username, willingness),
        )
        return True


def assign_offer(request_id: int, offer_id: int, username: str) -> bool:
    with get_connection() as conn:
        assigned = conn.execute(
            """
            UPDATE sandbox.divlab_requests r
            SET selected_offer_id = o.id
            FROM sandbox.divlab_offers o
            WHERE r.id = %s AND r.requester = %s AND r.closed_at IS NULL AND r.selected_offer_id IS NULL
              AND (r.closes_on IS NULL OR r.closes_on >= CURRENT_DATE)
              AND o.id = %s AND o.request_id = r.id
            RETURNING o.volunteer
            """,
            (request_id, username, offer_id),
        ).fetchone()
        if assigned:
            notify(conn, assigned["volunteer"], "divlab")
        return assigned is not None


def close_request(request_id: int, username: str, report_back: str) -> bool:
    report_back = report_back.strip()
    if not 1 <= len(report_back) <= 1000:
        raise ValueError("Enter a report back of up to 1,000 characters.")
    with get_connection() as conn:
        return conn.execute(
            """
            UPDATE sandbox.divlab_requests SET closed_at = clock_timestamp(), report_back = %s
            WHERE id = %s AND requester = %s AND closed_at IS NULL
            """,
            (report_back, request_id, username),
        ).rowcount == 1
