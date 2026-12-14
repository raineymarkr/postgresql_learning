"""Private, invite-by-username projects with one-level discussion threads."""

from psycopg import sql

from db import get_connection

RESOURCE_LINKS = {
    "link_seed_lot": ("project_seed_lots", "lot_id", "seed_lots"),
    "link_tool": ("project_tools", "tool_id", "tools"),
    "link_request": ("project_requests", "request_id", "divlab_requests"),
}


def list_projects(username):
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT p.id, p.title, p.archived_at FROM sandbox.projects p
            JOIN sandbox.project_members m ON m.project_id = p.id
            WHERE m.username = %s ORDER BY p.archived_at NULLS FIRST, lower(p.title), p.id
            """, (username,),
        ).fetchall()


def create_project(username, title, description):
    title, description = title.strip(), description.strip()
    if not 1 <= len(title) <= 100 or not 1 <= len(description) <= 1000 or "\0" in title + description:
        raise ValueError("Enter a title (up to 100 characters) and a description (up to 1,000).")
    with get_connection() as conn:
        project = conn.execute(
            "INSERT INTO sandbox.projects (owner, title, description) VALUES (%s, %s, %s) RETURNING id",
            (username, title, description),
        ).fetchone()
        conn.execute("INSERT INTO sandbox.project_members (project_id, username) VALUES (%s, %s)",
                     (project["id"], username))
        return project["id"]


def read_project(project_id, username):
    with get_connection() as conn:
        # Keep membership and content reads on the same snapshot.
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        project = conn.execute(
            """
            SELECT p.*, m.notify_updates, m.notify_replies
            FROM sandbox.projects p JOIN sandbox.project_members m ON m.project_id = p.id
            WHERE p.id = %s AND m.username = %s
            """, (project_id, username),
        ).fetchone()
        if not project:
            return None
        project["members"] = conn.execute(
            "SELECT username FROM sandbox.project_members WHERE project_id = %s ORDER BY username", (project_id,),
        ).fetchall()
        project["posts"] = conn.execute(
            """
            SELECT id, author, parent_id, body, created_at, redacted_at
            FROM sandbox.project_posts WHERE project_id = %s ORDER BY id
            """, (project_id,),
        ).fetchall()
        project["requests"] = conn.execute(
            """
            SELECT r.id, r.title FROM sandbox.project_requests p
            JOIN sandbox.divlab_requests r ON r.id = p.request_id
            WHERE p.project_id = %s ORDER BY r.id
            """, (project_id,),
        ).fetchall()
        project["seed_lots"] = conn.execute(
            """
            SELECT l.id, s.scientific_name FROM sandbox.project_seed_lots p
            JOIN sandbox.seed_lots l ON l.id = p.lot_id
            JOIN sandbox.species s ON s.id = l.species_id
            WHERE p.project_id = %s ORDER BY l.id
            """, (project_id,),
        ).fetchall()
        project["tools"] = conn.execute(
            """
            SELECT t.id, t.name, t.tag FROM sandbox.project_tools p
            JOIN sandbox.tools t ON t.id = p.tool_id
            WHERE p.project_id = %s ORDER BY lower(t.name), t.id
            """, (project_id,),
        ).fetchall()
        return project


def _notify_post(conn, project_id, post_id, author, parent_author):
    reply = parent_author is not None
    conn.execute(
        """
        INSERT INTO sandbox.member_notifications (recipient, kind, project_id, project_post_id, explanation)
        SELECT m.username, %s, m.project_id, %s, %s
        FROM sandbox.project_members m JOIN sandbox.web_accounts a USING (username)
        WHERE m.project_id = %s AND m.username <> %s AND a.enabled
            AND CASE WHEN %s THEN m.notify_replies AND m.username = %s ELSE m.notify_updates END
        ON CONFLICT DO NOTHING
        """, ("project_reply" if reply else "project_update", post_id,
              "You opted in to replies to your project updates." if reply else "You follow updates in this project.",
              project_id, author, reply, parent_author),
    )


def _change_resource(conn, project_id, action, target):
    action_name = action.removeprefix("un") if action.startswith("unlink_") else action
    table, column, resource = map(sql.Identifier, RESOURCE_LINKS[action_name])
    if action.startswith("unlink_"):
        conn.execute(sql.SQL("DELETE FROM sandbox.{} WHERE project_id = %s AND {} = %s").format(table, column),
                     (project_id, target))
        return
    if not conn.execute(sql.SQL("SELECT 1 FROM sandbox.{} WHERE id = %s").format(resource), (target,)).fetchone():
        raise ValueError("Choose an existing resource.")
    conn.execute(sql.SQL("INSERT INTO sandbox.{} (project_id, {}) VALUES (%s, %s) ON CONFLICT DO NOTHING")
                 .format(table, column), (project_id, target))


def change_project(project_id, username, action, *, target=None, body="", updates=False, replies=False):
    with get_connection() as conn:
        # Serialize membership, archive and discussion writes per project.
        project = conn.execute("SELECT owner, archived_at FROM sandbox.projects WHERE id = %s FOR UPDATE",
                               (project_id,)).fetchone()
        if not project or not conn.execute(
            "SELECT 1 FROM sandbox.project_members WHERE project_id = %s AND username = %s",
            (project_id, username),
        ).fetchone():
            return False
        is_owner = project["owner"] == username
        if action == "notification_preferences":
            conn.execute(
                """
                UPDATE sandbox.project_members SET notify_updates = %s, notify_replies = %s
                WHERE project_id = %s AND username = %s
                """, (updates, replies, project_id, username),
            )
            return True
        if action == "redact":
            removed = conn.execute(
                """
                UPDATE sandbox.project_posts SET body = '', redacted_at = clock_timestamp()
                WHERE project_id = %s AND id = %s AND (author = %s OR %s)
                """, (project_id, target, username, is_owner),
            ).rowcount
            if not removed:
                raise PermissionError("Only the author or project owner can redact a post.")
            conn.execute(
                "UPDATE sandbox.member_notifications SET dismissed_at = clock_timestamp() WHERE project_post_id = %s",
                (target,),
            )
            return True
        if project["archived_at"] and action != "remove_member":
            raise ValueError("This project is archived.")
        if action == "post":
            body = body.strip()
            if not 1 <= len(body) <= 2000 or "\0" in body:
                raise ValueError("Enter a post of up to 2,000 characters.")
            parent_author = None
            if target is not None:
                parent = conn.execute(
                    "SELECT author FROM sandbox.project_posts WHERE project_id = %s AND id = %s AND parent_id IS NULL",
                    (project_id, target),
                ).fetchone()
                if not parent:
                    raise ValueError("Choose an update in this project to reply to.")
                parent_author = parent["author"]
            post_id = conn.execute(
                """
                INSERT INTO sandbox.project_posts (project_id, author, parent_id, body)
                VALUES (%s, %s, %s, %s) RETURNING id
                """,
                (project_id, username, target, body),
            ).fetchone()["id"]
            _notify_post(conn, project_id, post_id, username, parent_author)
            return True
        if not is_owner:
            raise PermissionError("Only the project owner can manage access and links.")
        if action == "add_member":
            if not target or "\0" in target or not conn.execute(
                "SELECT 1 FROM sandbox.web_accounts WHERE username = %s AND enabled", (target,),
            ).fetchone():
                raise ValueError("Choose an enabled member by username.")
            conn.execute(
                """
                INSERT INTO sandbox.project_members (project_id, username)
                VALUES (%s, %s) ON CONFLICT DO NOTHING
                """, (project_id, target),
            )
        elif action == "remove_member":
            if target == username:
                raise ValueError("The owner cannot be removed.")
            conn.execute("DELETE FROM sandbox.project_members WHERE project_id = %s AND username = %s",
                         (project_id, target))
            conn.execute(
                """
                UPDATE sandbox.member_notifications SET dismissed_at = clock_timestamp()
                WHERE project_id = %s AND recipient = %s AND dismissed_at IS NULL
                """, (project_id, target),
            )
        elif action in RESOURCE_LINKS or action in {"unlink_seed_lot", "unlink_tool"}:
            _change_resource(conn, project_id, action, target)
        elif action == "archive":
            conn.execute("UPDATE sandbox.projects SET archived_at = clock_timestamp() WHERE id = %s", (project_id,))
        else:
            raise ValueError("Choose a project action.")
        return True
