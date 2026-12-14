"""Member requests, voluntary offers, and requester-led handoff."""

from datetime import date, datetime

from db import get_connection
from communications import notify, notify_divlab_matches, notify_divlab_participants
from divlab_topics import validate_topics


PARTICIPATION = {
    "offered": "Offered", "invited": "Invited, awaiting confirmation", "accepted": "Accepted",
    "declined": "Declined", "withdrawn": "Withdrawn", "completed": "Completed",
}
TRANSITIONS = {"accept": ("invited", "accepted"), "decline": ("invited", "declined"),
               "withdraw": (("offered", "accepted"), "withdrawn"), "complete": ("accepted", "completed")}

WILLINGNESS = {"eager": "Excited to help", "available": "Can help", "backup": "If nobody else can"}


def categories():
    with get_connection() as conn:
        return [row["name"] for row in conn.execute(
            "SELECT name FROM sandbox.divlab_categories ORDER BY lower(name)"
        ).fetchall()]


def add_category(name):
    name = name.strip()
    if not 1 <= len(name) <= 60 or "\0" in name:
        raise ValueError("Enter a category name of up to 60 characters.")
    with get_connection() as conn:
        added = conn.execute(
            "INSERT INTO sandbox.divlab_categories (name) VALUES (%s) ON CONFLICT DO NOTHING", (name,),
        ).rowcount
        if not added:
            raise ValueError("That category already exists.")


def _central_timestamp(conn, value):
    if not value:
        return None
    try:
        local = datetime.strptime(value, "%Y-%m-%dT%H:%M")
    except ValueError:
        raise ValueError("Enter a valid Central date and time.") from None
    row = conn.execute(
        """
        SELECT instant, instant AT TIME ZONE 'America/Chicago' AS wall_time,
               (instant - interval '1 hour') AT TIME ZONE 'America/Chicago' AS earlier_wall_time
        FROM (SELECT %s::timestamp AT TIME ZONE 'America/Chicago' AS instant) t
        """, (local,),
    ).fetchone()
    if row["wall_time"] != local or row["earlier_wall_time"] == local:
        raise ValueError("Choose a time outside the daylight-saving clock change.")
    return row["instant"]


def request_heading(request_id):
    with get_connection() as conn:
        return conn.execute(
            "SELECT id, title FROM sandbox.divlab_requests WHERE id = %s", (request_id,),
        ).fetchone()


def post_request(username: str, title: str, description: str, area: str, closes_on: date | None,
                 *, tags=(), expires="", desired="", urgency="normal", limit="", exchange="",
                 parent_request_id=None, topics=()) -> int:
    title, description, area = (value.strip() for value in (title, description, area))
    if (not 1 <= len(title) <= 120 or not 1 <= len(description) <= 2000 or len(area) > 120
            or any("\0" in value for value in (title, description, area))):
        raise ValueError("Enter a title and description; keep the area label to 120 characters.")
    tags = sorted(set(tags))
    if len(tags) > 5 or any(len(tag) > 60 or "\0" in tag for tag in tags):
        raise ValueError("Choose up to five categories.")
    if urgency not in {"normal", "urgent"} or len(exchange) > 300 or "\0" in exchange:
        raise ValueError("Choose a valid urgency and keep exchange details to 300 characters.")
    limit = limit.strip()
    if limit and (not limit.isascii() or not limit.isdecimal() or len(limit) > 3 or not 1 <= int(limit) <= 100):
        raise ValueError("The participation limit must be between 1 and 100.")
    if closes_on and expires:
        raise ValueError("Choose either a deadline time or a last day, not both.")
    with get_connection() as conn:
        topic_ids = validate_topics(conn, topics, 10)
        if parent_request_id is not None and not conn.execute(
            "SELECT 1 FROM sandbox.divlab_requests WHERE id = %s", (parent_request_id,),
        ).fetchone():
            raise ValueError("The original request does not exist.")
        if closes_on and closes_on < conn.execute("SELECT CURRENT_DATE AS today").fetchone()["today"]:
            raise ValueError("The last day to offer help cannot be in the past.")
        expires_at = _central_timestamp(conn, expires)
        desired_at = _central_timestamp(conn, desired)
        now = conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
        if (expires_at and expires_at <= now) or (desired_at and desired_at <= now):
            raise ValueError("Offer deadline and desired completion must be in the future.")
        if expires_at and desired_at and expires_at > desired_at:
            raise ValueError("The offer deadline cannot be after desired completion.")
        if tags and conn.execute(
            "SELECT count(*) AS total FROM sandbox.divlab_categories WHERE name = ANY(%s)", (tags,),
        ).fetchone()["total"] != len(tags):
            raise ValueError("Choose categories from the list.")
        request = conn.execute(
            """
            INSERT INTO sandbox.divlab_requests (requester, title, description, area, closes_on,
                    expires_at, desired_at, urgency, participant_limit, exchange_details, parent_request_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id
            """,
            (username, title, description, area or None, closes_on, expires_at, desired_at, urgency,
             int(limit) if limit else None, exchange.strip() or None, parent_request_id),
        ).fetchone()
        if tags:
            conn.execute(
                "INSERT INTO sandbox.divlab_request_categories SELECT %s, unnest(%s::text[])",
                (request["id"], tags),
            )
        if topic_ids:
            conn.execute(
                "INSERT INTO sandbox.divlab_request_topics SELECT %s, unnest(%s::int[])",
                (request["id"], topic_ids),
            )
        if tags or topic_ids:
            notify_divlab_matches(conn, request["id"], username)
        return request["id"]


def request_board(username: str, category: str = "") -> list[dict]:
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT r.id, r.requester, r.title, r.description, r.area, r.closes_on, r.report_back,
                   parent.id AS parent_id, parent.title AS parent_title,
                   COALESCE(children.followups, '[]'::jsonb) AS followups,
                   r.expires_at AT TIME ZONE 'America/Chicago' AS expires_central,
                   r.desired_at AT TIME ZONE 'America/Chicago' AS desired_central,
                   r.urgency, r.participant_limit, r.exchange_details,
                   ARRAY(SELECT c.category FROM sandbox.divlab_request_categories c
                         WHERE c.request_id = r.id ORDER BY c.category) AS categories,
                   ARRAY(SELECT t.name FROM sandbox.divlab_request_topics l JOIN sandbox.divlab_topics t ON t.id = l.topic_id
                         WHERE l.request_id = r.id AND t.kind = 'skill' ORDER BY t.name) AS skills,
                   ARRAY(SELECT t.name FROM sandbox.divlab_request_topics l JOIN sandbox.divlab_topics t ON t.id = l.topic_id
                         WHERE l.request_id = r.id AND t.kind = 'area' ORDER BY t.name) AS service_areas,
                   r.requester = %(user)s AS mine,
                   CASE WHEN r.closed_at IS NOT NULL THEN 'Closed'
                        WHEN slots.confirmed > 0 THEN 'Assigned'
                        WHEN r.closes_on < CURRENT_DATE OR r.expires_at <= statement_timestamp() THEN 'Expired'
                        ELSE 'Open' END AS status,
                   (r.closed_at IS NULL
                    AND (r.closes_on IS NULL OR r.closes_on >= CURRENT_DATE)
                    AND (r.expires_at IS NULL OR r.expires_at > statement_timestamp())) AS accepting_offers,
                   slots.used < coalesce(r.participant_limit, 1) AS has_space,
                   coalesce(r.participant_limit, 1) AS capacity, slots.confirmed, slots.used,
                   COALESCE(o.offers, '[]'::jsonb) AS offers
            FROM sandbox.divlab_requests r
            LEFT JOIN sandbox.divlab_requests parent ON parent.id = r.parent_request_id
            LEFT JOIN LATERAL (
                SELECT jsonb_agg(jsonb_build_object('id', child.id, 'title', child.title) ORDER BY child.id) AS followups
                FROM sandbox.divlab_requests child WHERE child.parent_request_id = r.id
            ) children ON TRUE
            CROSS JOIN LATERAL (
                SELECT count(*) FILTER (WHERE participation IN ('invited', 'accepted', 'completed')) AS used,
                       count(*) FILTER (WHERE participation IN ('accepted', 'completed')) AS confirmed
                FROM sandbox.divlab_offers WHERE request_id = r.id
            ) slots
            LEFT JOIN LATERAL (
                SELECT jsonb_agg(jsonb_build_object(
                    'id', v.id, 'volunteer', v.volunteer, 'willingness', v.willingness,
                    'participation', v.participation, 'completion_note', v.completion_note,
                    'legacy_selected', v.id IS NOT DISTINCT FROM r.selected_offer_id
                ) ORDER BY v.id) AS offers
                FROM sandbox.divlab_offers v
                WHERE v.request_id = r.id AND (r.requester = %(user)s OR v.volunteer = %(user)s)
            ) o ON TRUE
            WHERE %(category)s = '' OR EXISTS (
                SELECT 1 FROM sandbox.divlab_request_categories c
                WHERE c.request_id = r.id AND c.category = %(category)s
            )
            ORDER BY (r.closed_at IS NOT NULL), r.created_at DESC, r.id DESC
            """,
            {"user": username, "category": category},
        ).fetchall()


def offer_help(request_id: int, username: str, willingness: str) -> bool:
    if willingness not in WILLINGNESS:
        raise ValueError("Choose how willing you are to help.")
    with get_connection() as conn:
        # Serialize offers with assignment and closing so a late offer can't slip in.
        request = conn.execute(
            """
            SELECT id FROM sandbox.divlab_requests
            WHERE id = %s AND requester <> %s AND closed_at IS NULL
            FOR UPDATE
            """,
            (request_id, username),
        ).fetchone()
        if not request:
            return False
        if not conn.execute(
            """
            SELECT 1 FROM sandbox.divlab_requests WHERE id = %s
              AND (closes_on IS NULL OR closes_on >= CURRENT_DATE)
              AND (expires_at IS NULL OR expires_at > clock_timestamp())
            """, (request_id,),
        ).fetchone():
            return False
        return conn.execute(
            """
            INSERT INTO sandbox.divlab_offers (request_id, volunteer, willingness) VALUES (%s, %s, %s)
            ON CONFLICT (request_id, volunteer) DO UPDATE SET willingness = EXCLUDED.willingness
            WHERE divlab_offers.participation = 'offered'
            """,
            (request_id, username, willingness),
        ).rowcount == 1


def assign_offer(request_id: int, offer_id: int, username: str) -> bool:
    with get_connection() as conn:
        locked = conn.execute(
            "SELECT id FROM sandbox.divlab_requests WHERE id = %s AND requester = %s AND closed_at IS NULL FOR UPDATE",
            (request_id, username),
        ).fetchone()
        if not locked:
            return False
        invited = conn.execute(
            """
            UPDATE sandbox.divlab_offers o SET participation = 'invited'
            FROM sandbox.divlab_requests r
            WHERE r.id = %s AND o.request_id = r.id AND o.id = %s AND o.participation = 'offered'
              AND (r.closes_on IS NULL OR r.closes_on >= CURRENT_DATE)
              AND (r.expires_at IS NULL OR r.expires_at > clock_timestamp())
              AND (SELECT count(*) FROM sandbox.divlab_offers
                   WHERE request_id = r.id AND participation IN ('invited', 'accepted', 'completed'))
                  < coalesce(r.participant_limit, 1)
            RETURNING o.volunteer
            """,
            (request_id, offer_id),
        ).fetchone()
        if invited:
            notify(conn, invited["volunteer"], "divlab")
        return invited is not None


def respond_to_offer(request_id, username, action, note=""):
    if action not in TRANSITIONS:
        raise ValueError("Choose a valid participation action.")
    previous, next_state = TRANSITIONS[action]
    previous = list(previous) if isinstance(previous, tuple) else [previous]
    note = note.strip() if action == "complete" else ""
    if len(note) > 1000 or "\0" in note:
        raise ValueError("Keep the completion note to 1,000 characters.")
    with get_connection() as conn:
        locked = conn.execute(
            "SELECT id FROM sandbox.divlab_requests WHERE id = %s AND closed_at IS NULL FOR UPDATE",
            (request_id,),
        ).fetchone()
        if not locked:
            return False
        return conn.execute(
            """
            UPDATE sandbox.divlab_offers SET participation = %(state)s, completion_note = %(note)s,
                completed_at = CASE WHEN %(state)s = 'completed' THEN clock_timestamp() END
            WHERE request_id = %(request)s AND volunteer = %(user)s AND participation = ANY(%(previous)s)
            """, {"state": next_state, "note": note or None, "request": request_id,
                  "user": username, "previous": previous},
        ).rowcount == 1


def request_more_help(request_id, username):
    with get_connection() as conn:
        locked = conn.execute(
            "SELECT id FROM sandbox.divlab_requests WHERE id = %s AND requester = %s AND closed_at IS NULL FOR UPDATE",
            (request_id, username),
        ).fetchone()
        if not locked:
            return False
        updated = conn.execute(
            """
            UPDATE sandbox.divlab_requests SET participant_limit = coalesce(participant_limit, 1) + 1
            WHERE id = %s AND coalesce(participant_limit, 1) < 100
              AND (closes_on IS NULL OR closes_on >= CURRENT_DATE)
              AND (expires_at IS NULL OR expires_at > clock_timestamp())
            """, (request_id,),
        ).rowcount == 1
        if updated:
            notify_divlab_participants(conn, request_id)
        return updated


def close_request(request_id: int, username: str, report_back: str) -> bool:
    report_back = report_back.strip()
    if not 1 <= len(report_back) <= 1000:
        raise ValueError("Enter a report back of up to 1,000 characters.")
    with get_connection() as conn:
        updated = conn.execute(
            """
            UPDATE sandbox.divlab_requests SET closed_at = clock_timestamp(), report_back = %s
            WHERE id = %s AND requester = %s AND closed_at IS NULL
            """,
            (report_back, request_id, username),
        ).rowcount == 1
        if updated:
            notify_divlab_participants(conn, request_id, report=True)
        return updated
