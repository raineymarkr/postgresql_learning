"""Participant-scoped messages and opt-in delivery of in-app alerts."""

from db import get_connection


def notify(conn, recipient, kind, sender=None):
    conn.execute(
        """
        INSERT INTO sandbox.member_notifications (recipient, kind, sender)
        SELECT a.username, %s, %s
        FROM sandbox.web_accounts a
        LEFT JOIN sandbox.notification_preferences p USING (username)
        WHERE a.username = %s AND a.enabled
          AND coalesce(CASE WHEN %s = 'message' THEN p.messages ELSE p.divlab END, true)
          AND NOT EXISTS (
              SELECT 1 FROM sandbox.conversation_controls c
              WHERE c.owner = a.username AND c.peer = %s AND c.muted
          )
        """,
        (kind, sender, recipient, kind, sender),
    )


def preferences(username):
    with get_connection() as conn:
        return conn.execute(
            "SELECT messages, divlab FROM sandbox.notification_preferences WHERE username = %s",
            (username,),
        ).fetchone() or {"messages": True, "divlab": True}


def save_preferences(username, messages, divlab):
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO sandbox.notification_preferences (username, messages, divlab) VALUES (%s, %s, %s)
            ON CONFLICT (username) DO UPDATE SET messages = EXCLUDED.messages, divlab = EXCLUDED.divlab
            """,
            (username, messages, divlab),
        )


def notification_feed(username):
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT id, kind, sender, created_at, read_at FROM sandbox.member_notifications
            WHERE recipient = %s AND dismissed_at IS NULL ORDER BY id DESC LIMIT 50
            """, (username,),
        ).fetchall()


def unread_count(username):
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT count(*) AS total FROM sandbox.member_notifications
            WHERE recipient = %s AND read_at IS NULL AND dismissed_at IS NULL
            """,
            (username,),
        ).fetchone()["total"]


def header_activity(username):
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT EXISTS (
                       SELECT 1 FROM sandbox.direct_messages m WHERE recipient = %s AND read_at IS NULL
                       AND NOT EXISTS (SELECT 1 FROM sandbox.conversation_controls c
                           WHERE c.owner = m.recipient AND c.peer = m.sender AND (c.muted OR c.blocked))
                   )
                       AS unread_messages,
                   EXISTS (SELECT 1 FROM sandbox.member_notifications
                       WHERE recipient = %s AND read_at IS NULL AND dismissed_at IS NULL)
                       AS unread_notifications
            """, (username, username),
        ).fetchone()


def mark_messages_read(username, message_ids):
    if message_ids:
        with get_connection() as conn:
            conn.execute(
                """
                UPDATE sandbox.direct_messages SET read_at = now()
                WHERE recipient = %s AND id = ANY(%s) AND read_at IS NULL
                """, (username, message_ids),
            )


def mark_notifications_read(username, notification_id=None):
    where = "recipient = %s"
    params = (username,)
    if notification_id is not None:
        where += " AND id = %s"
        params += (notification_id,)
    with get_connection() as conn:
        return conn.execute(
            "UPDATE sandbox.member_notifications SET read_at = coalesce(read_at, now()) WHERE " + where,
            params,
        ).rowcount


def send_message(actor, recipient, body):
    body = body.strip()
    if not 1 <= len(body) <= 2000 or "\0" in body:
        raise ValueError("Enter a message of 1–2,000 characters.")
    sender = actor["username"]
    if not recipient or recipient == sender or "\0" in recipient:
        raise ValueError("Choose another enabled member.")
    with get_connection() as conn:
        pair = _lock_pair(conn, actor, recipient)
        if not pair["enabled"] or _either_blocked(conn, sender, recipient):
            raise ValueError("This member isn't currently accepting messages.")
        conn.execute(
            "INSERT INTO sandbox.direct_messages (sender, recipient, body) VALUES (%s, %s, %s)",
            (sender, recipient, body),
        )
        notify(conn, recipient, "message", sender)


def _lock_pair(conn, actor, peer):
    if not peer or peer == actor["username"] or "\0" in peer:
        raise ValueError("Choose another member.")
    # Controls and sends share the same pair locks, in username order.
    accounts = conn.execute(
        """
        SELECT username, enabled, auth_version FROM sandbox.web_accounts
        WHERE username IN (%s, %s) ORDER BY username FOR UPDATE
        """, (actor["username"], peer),
    ).fetchall()
    by_username = {row["username"]: row for row in accounts}
    current = by_username.get(actor["username"])
    if not current or not current["enabled"] or current["auth_version"] != actor["auth_version"]:
        raise PermissionError("Sign in again to manage messages.")
    if peer not in by_username:
        raise ValueError("Choose another member.")
    return by_username[peer]


def _either_blocked(conn, username, peer):
    return conn.execute(
        """
        SELECT EXISTS (SELECT 1 FROM sandbox.conversation_controls
        WHERE blocked AND ((owner = %s AND peer = %s) OR (owner = %s AND peer = %s))) AS blocked
        """, (username, peer, peer, username),
    ).fetchone()["blocked"]


def conversation_settings(username, peer):
    with get_connection() as conn:
        settings = conn.execute(
            "SELECT muted, blocked FROM sandbox.conversation_controls WHERE owner = %s AND peer = %s",
            (username, peer),
        ).fetchone() or {"muted": False, "blocked": False}
        return settings, not _either_blocked(conn, username, peer)


def set_conversation_control(actor, peer, action):
    username = actor["username"]
    changes = {"mute": ("muted", True), "unmute": ("muted", False),
               "block": ("blocked", True), "unblock": ("blocked", False)}
    column, value = changes[action]
    with get_connection() as conn:
        _lock_pair(conn, actor, peer)
        conn.execute(
            f"""
            INSERT INTO sandbox.conversation_controls (owner, peer, {column}) VALUES (%s, %s, %s)
            ON CONFLICT (owner, peer) DO UPDATE SET {column} = EXCLUDED.{column}
            """, (username, peer, value),
        )
        if value:
            conn.execute(
                """
                UPDATE sandbox.member_notifications SET dismissed_at = now()
                WHERE recipient = %s AND sender = %s AND kind = 'message' AND read_at IS NULL
                  AND dismissed_at IS NULL
                """, (username, peer),
            )


def report_message(username, message_id, reason):
    reason = reason.strip()
    if not 1 <= len(reason) <= 500 or "\0" in reason:
        raise ValueError("Enter a reason of up to 500 characters.")
    with get_connection() as conn:
        message = conn.execute(
            """
            SELECT sender FROM sandbox.direct_messages WHERE id = %s AND recipient = %s
            """, (message_id, username),
        ).fetchone()
        if message:
            conn.execute(
                """
                INSERT INTO sandbox.message_reports (message_id, reporter, reason)
                VALUES (%s, %s, %s) ON CONFLICT (message_id) DO NOTHING
                """, (message_id, username, reason),
            )
        return message["sender"] if message else None


def moderation_queue():
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT r.*, m.sender, m.body FROM sandbox.message_reports r
            JOIN sandbox.direct_messages m ON m.id = r.message_id
            ORDER BY (r.resolved_at IS NOT NULL), r.reported_at DESC LIMIT 100
            """,
        ).fetchall()


def resolve_report(steward, message_id):
    with get_connection() as conn:
        return conn.execute(
            """
            UPDATE sandbox.message_reports SET resolved_at = now(), resolved_by = %s
            WHERE message_id = %s AND resolved_at IS NULL
            """, (steward, message_id),
        ).rowcount == 1


def inbox(username):
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT peer, max(id) AS latest FROM (
                SELECT recipient AS peer, id FROM sandbox.direct_messages WHERE sender = %s
                UNION ALL
                SELECT sender AS peer, id FROM sandbox.direct_messages WHERE recipient = %s
            ) conversations GROUP BY peer ORDER BY latest DESC
            """,
            (username, username),
        ).fetchall()


def message_recipients(username):
    with get_connection() as conn:
        return conn.execute(
            "SELECT username FROM sandbox.web_accounts WHERE enabled AND username <> %s ORDER BY username",
            (username,),
        ).fetchall()


def conversation(username, peer, before):
    with get_connection() as conn:
        # Disabled participants remain visible to their original correspondents.
        return conn.execute(
            """
            SELECT id, sender, body, sent_at FROM sandbox.direct_messages
            WHERE ((sender = %s AND recipient = %s) OR (sender = %s AND recipient = %s))
              AND (%s::bigint IS NULL OR id < %s)
            ORDER BY id DESC LIMIT 51
            """,
            (username, peer, peer, username, before, before),
        ).fetchall()
