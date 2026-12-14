"""Participant contributions to closed Divlab requests."""

from db import get_connection


def _context(conn, request_id, username):
    return conn.execute(
        """
        SELECT r.id, r.title, r.requester, r.report_back,
               (r.requester = %(user)s OR EXISTS (
                   SELECT 1 FROM sandbox.divlab_offers o
                   WHERE o.request_id = r.id AND o.volunteer = %(user)s
                     AND o.participation IN ('accepted', 'completed')
               )) AS participant
        FROM sandbox.divlab_requests r WHERE r.id = %(id)s AND r.closed_at IS NOT NULL
        """, {"user": username, "id": request_id},
    ).fetchone()


def read_report(request_id, username):
    with get_connection() as conn:
        report = _context(conn, request_id, username)
        if not report:
            return None
        report["contributions"] = conn.execute(
            """
            SELECT author, audience, body, updated_at, redacted_at
            FROM sandbox.divlab_report_contributions
            WHERE request_id = %s AND (audience = 'members' OR %s)
            ORDER BY author
            """, (request_id, report["participant"]),
        ).fetchall()
        return report


def change_report(request_id, username, action, body="", audience="participants"):
    with get_connection() as conn:
        report = _context(conn, request_id, username)
        if not report or not report["participant"]:
            raise PermissionError("Only participants can contribute to this report.")
        if action == "redact_summary":
            if username != report["requester"]:
                raise PermissionError("Only the requester can redact the summary.")
            conn.execute("UPDATE sandbox.divlab_requests SET report_back = 'Summary redacted by requester.' WHERE id = %s",
                         (request_id,))
        elif action == "redact":
            conn.execute(
                """
                UPDATE sandbox.divlab_report_contributions
                SET body = '', redacted_at = clock_timestamp(), updated_at = clock_timestamp()
                WHERE request_id = %s AND author = %s AND redacted_at IS NULL
                """, (request_id, username),
            )
        elif action == "save":
            body = body.strip()
            if audience not in {"participants", "members"} or not 1 <= len(body) <= 2000 or "\0" in body:
                raise ValueError("Enter up to 2,000 characters and choose an audience.")
            conn.execute(
                """
                INSERT INTO sandbox.divlab_report_contributions (request_id, author, audience, body)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (request_id, author) DO UPDATE SET body = EXCLUDED.body,
                    audience = EXCLUDED.audience, redacted_at = NULL, updated_at = clock_timestamp()
                """, (request_id, username, audience, body),
            )
        else:
            raise ValueError("Choose a report action.")
