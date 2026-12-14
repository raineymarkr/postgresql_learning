"""Browser identities for one pilot group; PostgreSQL is the source of truth."""

import hashlib
import json
import re
import secrets
from pathlib import Path

from psycopg import errors
from werkzeug.security import check_password_hash, generate_password_hash

from db import get_connection


def bootstrap_accounts(filename):
    with get_connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(20420120)")
        if conn.execute("SELECT 1 FROM sandbox.web_accounts LIMIT 1").fetchone():
            return
        if not filename:
            raise ValueError("Set SEEDBANK_ACCOUNTS_FILE to bootstrap the first steward.")
        accounts = json.loads(Path(filename).read_text(encoding="utf-8"))
        if not any(account["role"] == "steward" for account in accounts.values()):
            raise ValueError("The bootstrap file must contain a steward.")
        for username, account in accounts.items():
            conn.execute(
                "INSERT INTO sandbox.web_accounts (username, role, password_hash) VALUES (%s, %s, %s)",
                (username, account["role"], account["password_hash"]),
            )


def find_account(username):
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT username, role, enabled, password_hash, auth_version, avatar_png IS NOT NULL AS has_avatar
            FROM sandbox.web_accounts WHERE username = %s
            """, (username,),
        ).fetchone()


def list_accounts():
    with get_connection() as conn:
        return conn.execute(
            "SELECT username, role, enabled FROM sandbox.web_accounts ORDER BY username",
        ).fetchall()


def _require_steward(conn, actor):
    # Serialize access changes so two stewards cannot remove each other's access.
    conn.execute("SELECT pg_advisory_xact_lock(20420120)")
    steward = conn.execute(
        """
        SELECT 1 FROM sandbox.web_accounts
        WHERE username = %s AND role = 'steward' AND enabled AND auth_version = %s
        """,
        (actor["username"], actor["auth_version"]),
    ).fetchone()
    if not steward:
        raise PermissionError("Steward access is required.")


def _digest(code):
    return hashlib.sha256(code.encode()).hexdigest()


def issue_invite(actor):
    code = secrets.token_urlsafe(32)
    with get_connection() as conn:
        _require_steward(conn, actor)
        conn.execute(
            """
            INSERT INTO sandbox.registration_invites (digest, issued_by, expires_at)
            VALUES (%s, %s, now() + interval '7 days')
            """,
            (_digest(code), actor["username"]),
        )
    return code


REGISTRATION_PASSWORD_MINIMUM = 7


def _new_password_hash(password, confirmation, *, minimum=12):
    if not minimum <= len(password) <= 256:
        raise ValueError(f"Use a password between {minimum} and 256 characters.")
    if password != confirmation:
        raise ValueError("The new passwords do not match.")
    return generate_password_hash(password)


def register_account(code, username, password, confirmation):
    username = username.strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{2,39}", username):
        raise ValueError("Use 3–40 lowercase letters, numbers, hyphens or underscores; start with a letter or number.")
    code = code.strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", code):
        raise ValueError("This invite is invalid, expired, or already used.")
    try:
        with get_connection() as conn:
            invite = conn.execute(
                """
                SELECT digest FROM sandbox.registration_invites
                WHERE digest = %s AND expires_at > now() AND claimed_by IS NULL
                FOR UPDATE
                """,
                (_digest(code),),
            ).fetchone()
            if not invite:
                raise ValueError("This invite is invalid, expired, or already used.")
            conn.execute(
                "INSERT INTO sandbox.web_accounts (username, role, password_hash) VALUES (%s, 'member', %s)",
                (username, _new_password_hash(password, confirmation, minimum=REGISTRATION_PASSWORD_MINIMUM)),
            )
            conn.execute(
                "UPDATE sandbox.registration_invites SET claimed_by = %s WHERE digest = %s",
                (username, invite["digest"]),
            )
    except errors.UniqueViolation:
        raise ValueError("That username is already taken.") from None


def change_password(actor, current_password, password, confirmation):
    if not check_password_hash(actor["password_hash"], current_password):
        raise ValueError("Current password is incorrect.")
    password_hash = _new_password_hash(password, confirmation)
    with get_connection() as conn:
        updated = conn.execute(
            """
            UPDATE sandbox.web_accounts SET password_hash = %s, auth_version = auth_version + 1
            WHERE username = %s AND enabled AND auth_version = %s
            """,
            (password_hash, actor["username"], actor["auth_version"]),
        )
        if not updated.rowcount:
            raise PermissionError("Sign in again before changing your password.")


def issue_recovery(actor, username):
    code = secrets.token_urlsafe(32)
    with get_connection() as conn:
        _require_steward(conn, actor)
        target = conn.execute(
            "SELECT auth_version FROM sandbox.web_accounts WHERE username = %s AND enabled FOR UPDATE",
            (username,),
        ).fetchone()
        if not target:
            raise ValueError("Choose an enabled account.")
        conn.execute(
            """
            INSERT INTO sandbox.password_recovery (username, digest, issued_by, auth_version, expires_at)
            VALUES (%s, %s, %s, %s, now() + interval '1 hour')
            ON CONFLICT (username) DO UPDATE SET digest = EXCLUDED.digest,
                issued_by = EXCLUDED.issued_by, auth_version = EXCLUDED.auth_version,
                expires_at = EXCLUDED.expires_at, used_at = NULL
            """,
            (username, _digest(code), actor["username"], target["auth_version"]),
        )
    return code


def recover_password(username, code, password, confirmation):
    invalid = "This recovery code is invalid, expired, or already used."
    code, username = code.strip(), username.strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", code) or "\0" in username:
        raise ValueError(invalid)
    with get_connection() as conn:
        target = conn.execute(
            "SELECT auth_version FROM sandbox.web_accounts WHERE username = %s AND enabled FOR UPDATE",
            (username,),
        ).fetchone()
        if not target:
            raise ValueError(invalid)
        used = conn.execute(
            """
            UPDATE sandbox.password_recovery SET used_at = now()
            WHERE username = %s AND digest = %s AND auth_version = %s
              AND used_at IS NULL AND expires_at > now()
            """,
            (username, _digest(code), target["auth_version"]),
        )
        if not used.rowcount:
            raise ValueError(invalid)
        conn.execute(
            """
            UPDATE sandbox.web_accounts SET password_hash = %s, auth_version = auth_version + 1
            WHERE username = %s
            """,
            (_new_password_hash(password, confirmation), username),
        )


def set_access(actor, username, role, enabled):
    if role not in {"member", "steward"} or enabled not in {"yes", "no"}:
        raise ValueError("Choose a valid role and access status.")
    active = enabled == "yes"
    with get_connection() as conn:
        _require_steward(conn, actor)
        target = conn.execute(
            "SELECT role, enabled FROM sandbox.web_accounts WHERE username = %s FOR UPDATE",
            (username,),
        ).fetchone()
        if not target:
            raise ValueError("Account not found.")
        if target["role"] == role and target["enabled"] == active:
            return
        if target["enabled"] and target["role"] == "steward" and (not active or role != "steward"):
            other = conn.execute(
                "SELECT 1 FROM sandbox.web_accounts WHERE enabled AND role = 'steward' AND username <> %s",
                (username,),
            ).fetchone()
            if not other:
                raise ValueError("Keep at least one enabled steward.")
        conn.execute(
            """
            UPDATE sandbox.web_accounts SET role = %s, enabled = %s, auth_version = auth_version + 1
            WHERE username = %s
            """,
            (role, active, username),
        )
