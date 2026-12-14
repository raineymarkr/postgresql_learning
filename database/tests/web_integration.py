"""Verify browser authorization and intake with the isolated database."""

import csv
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO, StringIO
import json
import re
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import psycopg
from PIL import Image
from psycopg import errors
from werkzeug.security import generate_password_hash


def check_browser_intake(connection_options: dict, passwords: dict) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
    from web import create_app

    with TemporaryDirectory() as directory:
        accounts = Path(directory) / "accounts.json"
        accounts.write_text(json.dumps({
            username: {"role": role, "password_hash": generate_password_hash(passwords[username])}
            for username, role in (("member", "member"), ("neighbor", "member"), ("steward", "steward"))
        }), encoding="utf-8")
        settings = {
            "SEEDBANK_ACCOUNTS_FILE": str(accounts),
            "SEEDBANK_SESSION_KEY": "isolated-browser-test-session-key-only",
            "SEEDBANK_LOCAL_HTTP": "1",
            "DB_HOST": connection_options["host"],
            "DB_PORT": str(connection_options["port"]),
            "DB_NAME": connection_options["dbname"],
            "DB_USER": "intake_steward",
            "DB_PASSWORD": connection_options["password"],
        }
        with patch.dict("os.environ", settings):
            app = create_app()
            app.testing = True

            def token(client):
                with client.session_transaction() as session:
                    return session["csrf"]

            def sign_in(client, username):
                assert client.get("/login").status_code == 200
                response = client.post("/login", data={
                    "csrf": token(client), "username": username, "password": passwords[username],
                })
                assert response.status_code == 303

            visitor = app.test_client()
            assert b"Join with an invite" in visitor.get("/").data
            assert visitor.get("/inventory").location == "/login"
            assert visitor.get("/messages").location == "/login"
            assert visitor.get("/notifications").location == "/login"
            assert visitor.post("/", data={"action": "species"}).status_code == 400
            visitor.get("/login")
            assert visitor.post("/login", data={
                "csrf": token(visitor), "username": "steward", "password": "wrong",
            }).status_code == 401
            assert visitor.post("/", data={"csrf": token(visitor), "action": "species"}).location == "/login"

            member = app.test_client()
            sign_in(member, "member")
            assert visitor.get("/members/member").location == "/login"
            assert member.get("/account/profile").status_code == 200
            profile = {"csrf": token(member), "display_name": "Community Gardener",
                       "operating_area": "Private coarse district", "travel_miles": "0",
                       "availability_days": ["1", "7"], "available": "on", "public_fields": ["display_name"]}
            assert member.post("/account/profile", data={**profile, "csrf": "wrong"}).status_code == 400
            assert member.post("/account/profile", data={**profile, "travel_miles": "-1"}).status_code == 400
            assert member.post("/account/profile", data=profile).status_code == 303
            other = app.test_client()
            sign_in(other, "neighbor")
            shared = other.get("/members/member")
            assert b"Community Gardener" in shared.data and b"Private coarse district" not in shared.data
            assert b"Private coarse district" in member.get("/members/member").data
            assert other.post("/members/member", data={"csrf": token(other)}).status_code == 405
            assert other.get("/members/no-such-account").status_code == 404
            assert member.post("/account/profile", data={**profile, "public_fields": []}).status_code == 303
            assert b"Community Gardener" not in other.get("/members/member").data
            assert b"Your workspace" in member.get("/").data
            assert b'aria-label="Account"' in member.get("/").data
            assert b'>ME</span>' in member.get("/").data
            assert visitor.get("/account/avatar").status_code == 404
            assert visitor.get("/account/activity").status_code == 401
            avatar_data = BytesIO()
            Image.new("RGB", (240, 120), "green").save(avatar_data, format="JPEG")
            image_bytes = avatar_data.getvalue()
            assert member.post("/account/avatar", data={
                "csrf": "wrong", "avatar": (BytesIO(image_bytes), "portrait.jpg"),
            }).status_code == 400
            assert member.post("/account/avatar", data={
                "csrf": token(member), "avatar": (BytesIO(b"<svg/>"), "portrait.png"),
            }).status_code == 400
            assert member.post("/account/avatar", data={
                "csrf": token(member), "avatar": (BytesIO(image_bytes), "portrait.jpg"),
            }).status_code == 303
            response = member.get("/account/avatar")
            assert response.mimetype == "image/png"
            with Image.open(BytesIO(response.data)) as avatar:
                assert avatar.size == (128, 128) and not avatar.info
            assert b'src="/account/avatar"' in member.get("/").data
            assert member.post("/account/avatar", data={
                "csrf": token(member), "action": "remove",
            }).status_code == 303
            assert member.get("/account/avatar").status_code == 404
            assert b"Species catalog" in member.get("/inventory").data
            assert b"Register species" not in member.get("/inventory").data
            assert member.post("/", data={
                "csrf": token(member), "action": "species", "scientific_name": "Forbidden",
            }).status_code == 403

            steward = app.test_client()
            sign_in(steward, "steward")
            steward.get("/accounts")
            assert member.get("/accounts").status_code == 403
            assert member.post("/accounts", data={"csrf": token(member), "action": "invite"}).status_code == 403
            assert steward.post("/accounts", data={
                "csrf": token(steward), "action": "access", "username": "steward",
                "role": "member", "enabled": "yes",
            }).status_code == 400
            invitation = steward.post("/accounts", data={"csrf": token(steward), "action": "invite"})
            code = re.search(rb'id="invite-code" value="([^"]+)"', invitation.data)[1].decode()
            assert invitation.headers["Cache-Control"] == "no-store"
            assert b'minlength="7"' in visitor.get("/register").data
            initial_password = "test-07"
            signup = {"csrf": token(visitor), "invite": code, "username": "new-member", "role": "steward",
                      "password": initial_password, "confirmation": initial_password}
            assert visitor.post("/register", data={**signup, "username": "member"}).status_code == 400
            too_short = visitor.post("/register", data={**signup, "password": "test06", "confirmation": "test06"})
            assert too_short.status_code == 400 and b"between 7 and 256 characters" in too_short.data
            assert visitor.post("/register", data=signup).location == "/login"
            assert visitor.post("/register", data={**signup, "username": "another-member"}).status_code == 400
            passwords["new-member"] = initial_password
            new_member = app.test_client()
            other_session = app.test_client()
            sign_in(new_member, "new-member")
            sign_in(other_session, "new-member")
            assert new_member.get("/accounts").status_code == 403
            assert b"new-member" in new_member.get("/account").data
            changed_password = "replacement-test-password"
            password_form = {"csrf": token(new_member), "password": changed_password, "confirmation": changed_password}
            assert new_member.post("/account", data={**password_form, "current_password": "wrong"}).status_code == 400
            short_change = new_member.post("/account", data={
                **password_form, "current_password": initial_password, "password": "other07", "confirmation": "other07",
            })
            assert short_change.status_code == 400 and b"between 12 and 256 characters" in short_change.data
            assert new_member.post("/account", data={**password_form, "current_password": initial_password}).location == "/login"
            assert other_session.get("/account").location == "/login"
            passwords["new-member"] = changed_password
            sign_in(new_member, "new-member")
            access = {"csrf": token(steward), "action": "access", "username": "new-member", "role": "member"}
            assert steward.post("/accounts", data={**access, "enabled": "no"}).status_code == 303
            assert new_member.get("/account").location == "/login"
            new_member.get("/login")
            assert new_member.post("/login", data={
                "csrf": token(new_member), "username": "new-member", "password": changed_password,
            }).status_code == 401
            assert steward.post("/accounts", data={**access, "enabled": "yes"}).status_code == 303
            sign_in(new_member, "new-member")
            assert new_member.get("/account").status_code == 200
            recovery = {"csrf": token(steward), "action": "recovery", "username": "new-member"}
            assert new_member.post("/accounts", data={**recovery, "csrf": token(new_member)}).status_code == 403

            def recovery_code():
                response = steward.post("/accounts", data=recovery)
                assert response.headers["Cache-Control"] == "no-store"
                return re.search(rb'id="recovery-code" value="([^"]+)"', response.data)[1].decode()

            obsolete, active = recovery_code(), recovery_code()
            visitor.get("/recover")
            reset_password = "recovered-test-password"
            reset = {"csrf": token(visitor), "username": "new-member", "password": reset_password,
                     "confirmation": reset_password, "code": active}
            assert visitor.post("/recover", data={**reset, "code": obsolete}).status_code == 400
            assert visitor.post("/recover", data={**reset, "username": "member"}).status_code == 400
            assert visitor.post("/recover", data={**reset, "confirmation": "different"}).status_code == 400
            short_reset = visitor.post("/recover", data={**reset, "password": "other07", "confirmation": "other07"})
            assert short_reset.status_code == 400 and b"between 12 and 256 characters" in short_reset.data
            assert visitor.post("/recover", data=reset).location == "/login"
            visitor.get("/recover")
            assert visitor.post("/recover", data={**reset, "csrf": token(visitor)}).status_code == 400
            assert new_member.get("/messages").location == "/login"
            passwords["new-member"] = reset_password
            sign_in(new_member, "new-member")
            new_member.get("/messages")
            dm = {"csrf": token(new_member), "recipient": "member", "sender": "steward",
                  "body": "Private synthetic message <b>not markup</b>"}
            assert new_member.post("/messages", data={**dm, "csrf": "invalid"}).status_code == 400
            assert new_member.post("/messages", data={**dm, "recipient": "missing-member"}).status_code == 400
            assert new_member.post("/messages", data=dm).status_code == 303
            home = member.get("/").data
            assert b'aria-description="Unread messages"' in home
            assert b'aria-description="Unread notifications"' in home
            assert member.get("/account/activity").json == {
                "unread_messages": True, "unread_notifications": True,
            }
            thread = member.get("/messages", query_string={"with": "new-member"})
            assert b"Private synthetic message &lt;b&gt;not markup&lt;/b&gt;" in thread.data
            assert b"Private synthetic message" not in steward.get("/messages?with=new-member").data
            assert b"Private synthetic message" not in steward.get("/messages?with=member").data
            assert b'aria-description="Unread messages"' not in thread.data
            assert b'aria-description="Unread notifications"' in thread.data
            assert member.get("/account/activity").json == {
                "unread_messages": False, "unread_notifications": True,
            }
            alerts = member.get("/notifications")
            assert b"Message from new-member" in alerts.data
            alert_id = re.search(rb'name="id" value="(\d+)"', alerts.data)[1].decode()
            assert steward.post("/notifications", data={
                "csrf": token(steward), "action": "read", "id": alert_id,
            }).status_code == 404
            assert member.post("/notifications", data={
                "csrf": token(member), "action": "read", "id": alert_id,
            }).status_code == 303
            assert b'aria-description="Unread notifications"' not in member.get("/").data
            assert b"Save preferences" not in member.get("/notifications").data
            assert b"Notification settings" in member.get("/account").data
            assert member.post("/account", data={
                "csrf": token(member), "action": "preferences", "divlab": "on",
            }).status_code == 303
            assert new_member.post("/messages", data={**dm, "body": "Delivered with alerts off"}).status_code == 303
            home = member.get("/").data
            assert b'aria-description="Unread messages"' in home
            assert b'aria-description="Unread notifications"' not in home
            assert b"Delivered with alerts off" in member.get("/messages?with=new-member").data
            assert member.post("/account", data={
                "csrf": token(member), "action": "preferences", "messages": "on", "divlab": "on",
            }).status_code == 303
            control = {"csrf": token(member), "recipient": "new-member"}
            assert member.post("/messages", data={**control, "action": "mute"}).status_code == 303
            assert new_member.post("/messages", data={**dm, "body": "Muted conversation message"}).status_code == 303
            assert member.get("/account/activity").json == {"unread_messages": False, "unread_notifications": False}
            muted_thread = member.get("/messages?with=new-member")
            assert b"Muted conversation message" in muted_thread.data
            assert b"Unmute conversation" in muted_thread.data
            report_id = re.findall(rb'name="id" value="(\d+)"', muted_thread.data)[-1].decode()
            assert new_member.post("/messages", data={
                "csrf": token(new_member), "action": "report", "id": report_id, "reason": "Not mine to report",
            }).status_code == 404
            report = {**control, "action": "report", "id": report_id, "reason": "Synthetic moderation report"}
            assert member.post("/messages", data=report).status_code == 303
            assert member.post("/messages", data={**report, "reason": "Replacement reason"}).status_code == 303
            assert member.get("/message-reports").status_code == 403
            queue = steward.get("/message-reports").data
            assert b"Muted conversation message" in queue and b"Synthetic moderation report" in queue
            assert b"Delivered with alerts off" not in queue and b"Replacement reason" not in queue
            resolution = {"csrf": token(steward), "id": report_id}
            assert steward.post("/message-reports", data=resolution).status_code == 303
            assert b"Resolved by steward" in steward.get("/message-reports").data
            assert member.post("/messages", data={**control, "action": "block"}).status_code == 303
            assert new_member.post("/messages", data=dm).status_code == 400
            assert member.post("/messages", data={**control, "body": "Blocked outgoing"}).status_code == 400
            assert member.post("/messages", data={**control, "action": "unblock"}).status_code == 303
            assert member.post("/messages", data={**control, "action": "unmute"}).status_code == 303
            assert new_member.post("/messages", data=dm).status_code == 303
            assert member.get("/messages?with=new-member").status_code == 200
            print("PASS: mute, bidirectional blocks, participant-only reports, and steward resolution", flush=True)
            print("PASS: recovery, private messaging, notification ownership and preferences", flush=True)
            print("PASS: invite registration, password changes, and account access boundaries", flush=True)
            assert b"Register species" in steward.get("/inventory").data
            form = {"csrf": token(steward), "action": "species", "scientific_name": "Browser test species"}
            assert steward.post("/", data={**form, "csrf": "invalid"}).status_code == 400
            response = steward.post("/", data=form, follow_redirects=True)
            assert response.status_code == 200 and b"Species registered." in response.data
            assert steward.post("/", data=form).status_code == 409
            with psycopg.connect(**connection_options) as owner:
                species_id = owner.execute(
                    "SELECT id FROM sandbox.species WHERE scientific_name = 'Browser test species'"
                ).fetchone()[0]
                lot = {"csrf": token(steward), "action": "lot", "species_id": species_id}
                assert steward.post("/", data={**lot, "opening_seeds": "-1"}).status_code == 400
                assert steward.post("/", data={**lot, "opening_seeds": "24"}).status_code == 303
                assert owner.execute(
                    """
                    SELECT count(*), sum(e.quantity_change) FROM sandbox.seed_lots l
                    JOIN sandbox.inventory_events e ON e.lot_id = l.id WHERE l.species_id = %s
                    """,
                    (species_id,),
                ).fetchone() == (1, 24)
                lots = owner.execute(
                    "SELECT id FROM sandbox.seed_lots WHERE species_id = %s", (species_id,)
                ).fetchall()
                assert len(lots) == 1
                lot_id = lots[0][0]
                with owner.transaction():
                    owner.execute("SET LOCAL ROLE seedbank_test_app")
                    try:
                        with owner.transaction():
                            owner.execute(
                                """
                                INSERT INTO sandbox.inventory_events (lot_id, quantity_change, reason)
                                VALUES (%s, 1, 'CORRECTION')
                                """,
                                (lot_id,),
                            )
                    except errors.CheckViolation as exc:
                        assert exc.diag.constraint_name == "correction_requires_metadata"
                    else:
                        raise AssertionError("Database accepted an unattributed correction")
                owner.rollback()
                url = f"/lots/{lot_id}"
                assert visitor.get(url).location == "/login"
                assert b"24 seeds available" in steward.get(url).data
                correction = {"change": "-4", "explanation": "Recounted after sorting", "actor": "forged"}
                assert member.post(url, data={**correction, "csrf": token(member)}).status_code == 403
                form = {**correction, "csrf": token(steward)}
                assert steward.post(url, data={**form, "csrf": "invalid"}).status_code == 400
                assert steward.post(url, data={**form, "explanation": " "}).status_code == 400
                assert steward.post(url, data={**form, "change": "-25"}).status_code == 400
                response = steward.post(url, data=form, follow_redirects=True)
                assert response.status_code == 200 and b"20 seeds available" in response.data
                assert b"steward: Recounted after sorting" in response.data
                member_history = member.get(url)
                assert b"20 seeds available" in member_history.data
                assert b"Recounted after sorting" not in member_history.data
                assert b"Record correction" not in member_history.data
                assert owner.execute(
                    """
                    SELECT quantity_change, reason, actor, explanation
                    FROM sandbox.inventory_events WHERE lot_id = %s ORDER BY id
                    """,
                    (lot_id,),
                ).fetchall() == [
                    (24, "OPENING_BALANCE", None, None),
                    (-4, "CORRECTION", "steward", "Recounted after sorting"),
                ]
                batch = {
                    "action": "start_batch", "started_on": "2026-12-01",
                    "seed_count": "5", "growing_location": "Private garden",
                }
                assert member.post(url, data={**batch, "csrf": token(member)}).status_code == 403
                batch["csrf"] = token(steward)
                assert steward.post(url, data={**batch, "seed_count": "21"}).status_code == 400
                # Model a failure after the ledger insert using the isolated runtime grants.
                owner.execute("REVOKE INSERT (withdrawal_id) ON sandbox.propagation_batches FROM seedbank_test_app")
                owner.commit()
                assert steward.post(url, data=batch).status_code == 503
                assert owner.execute("SELECT sandbox.get_lot_balance(%s)", (lot_id,)).fetchone()[0] == 20
                owner.execute("GRANT INSERT (withdrawal_id) ON sandbox.propagation_batches TO seedbank_test_app")
                owner.commit()
                assert steward.post(url, data=batch).status_code == 303
                assert steward.post(url, data={**batch, "seed_count": "2"}).status_code == 303
                batches = owner.execute(
                    """
                    SELECT b.id, e.quantity_change FROM sandbox.propagation_batches b
                    JOIN sandbox.inventory_events e ON e.id = b.withdrawal_id
                    WHERE e.lot_id = %s ORDER BY b.id
                    """,
                    (lot_id,),
                ).fetchall()
                assert [change for _, change in batches] == [-5, -2]
                outcome = {
                    "csrf": token(steward), "action": "outcome", "batch_id": batches[0][0],
                    "produced": "3", "surviving": "2", "survived_to_planting": "yes",
                }
                assert steward.post(url, data={**outcome, "surviving": "4"}).status_code == 400
                assert steward.post(url, data=outcome).status_code == 303
                steward_history = steward.get(url).data
                assert b"13 seeds available" in steward_history
                assert b"Survived to planting: Yes" in steward_history
                assert b"Private garden" in steward_history
                member_history = member.get(url).data
                assert b"13 seeds available" in member_history
                assert b"Private garden" not in member_history
                assert b"Update outcome" not in member_history
                distribution = {
                    "csrf": token(steward), "action": "distribution", "request_id": str(uuid4()),
                    "distributed_on": "2026-12-10", "quantity": "4", "recipient": "Private recipient",
                    "destination": "Private destination", "purpose": "Garden share", "notes": "Private notes",
                }
                assert member.post(url, data={**distribution, "csrf": token(member)}).status_code == 403
                assert steward.post(url, data={**distribution, "quantity": "14"}).status_code == 400
                owner.execute("REVOKE INSERT (request_id) ON sandbox.distributions FROM seedbank_test_app")
                owner.commit()
                assert steward.post(url, data=distribution).status_code == 503
                assert owner.execute("SELECT sandbox.get_lot_balance(%s)", (lot_id,)).fetchone()[0] == 13
                owner.execute("GRANT INSERT (request_id) ON sandbox.distributions TO seedbank_test_app")
                owner.commit()
                assert steward.post(url, data=distribution).status_code == 303
                assert steward.post(url, data=distribution).status_code == 303
                seedling_distribution = {
                    **distribution, "request_id": str(uuid4()), "quantity": "1", "batch_id": batches[0][0],
                }
                assert steward.post(url, data={**seedling_distribution, "batch_id": batches[1][0]}).status_code == 400
                assert steward.post(url, data={**seedling_distribution, "batch_id": 9223372036854775807}).status_code == 404
                assert steward.post(url, data=seedling_distribution).status_code == 303
                assert steward.post(url, data={
                    **seedling_distribution, "request_id": str(uuid4()), "quantity": "2",
                }).status_code == 400
                assert steward.post(url, data={**outcome, "surviving": "0"}).status_code == 400
                assert owner.execute(
                    """
                    SELECT batch_id, quantity, actor FROM sandbox.distribution_history
                    WHERE lot_id = %s ORDER BY id
                    """,
                    (lot_id,),
                ).fetchall() == [(None, 4, "steward"), (batches[0][0], 1, "steward")]
                assert owner.execute("SELECT sandbox.get_lot_balance(%s)", (lot_id,)).fetchone()[0] == 9
                assert b"Private recipient" in steward.get(url).data
                member_history = member.get(url).data
                assert b"9 seeds available" in member_history
                assert b"1 seedlings from batch" in member_history
                for private in (b"Private recipient", b"Private destination", b"Garden share", b"Private notes"):
                    assert private not in member_history
                planting = {
                    "csrf": token(steward), "action": "planting", "request_id": str(uuid4()),
                    "distributed_on": "2026-12-11", "quantity": "2",
                    "planting_location": "Private planting site", "notes": "Private planting notes",
                }
                assert member.post(url, data={**planting, "csrf": token(member)}).status_code == 403
                assert steward.post(url, data={**planting, "planting_location": " "}).status_code == 400
                assert steward.post(url, data=planting).status_code == 303
                assert steward.post(url, data=planting).status_code == 303
                seedling_planting = {**planting, "request_id": str(uuid4()), "batch_id": batches[0][0]}
                assert steward.post(url, data=seedling_planting).status_code == 400
                assert steward.post(url, data={**seedling_planting, "quantity": "1"}).status_code == 303
                assert steward.post(url, data={
                    **seedling_distribution, "request_id": str(uuid4()), "quantity": "1",
                }).status_code == 400
                assert owner.execute("SELECT sandbox.get_lot_balance(%s)", (lot_id,)).fetchone()[0] == 7
                plantings = owner.execute(
                    """
                    SELECT id, batch_id, quantity FROM sandbox.distribution_history
                    WHERE lot_id = %s AND kind = 'planting' ORDER BY id
                    """,
                    (lot_id,),
                ).fetchall()
                assert [(batch, quantity) for _, batch, quantity in plantings] == [(None, 2), (batches[0][0], 1)]
                observation = {
                    "action": "observation", "csrf": token(steward), "planting_id": plantings[1][0],
                    "request_id": str(uuid4()), "observed_on": "2026-12-12", "surviving": "1",
                }
                assert member.post(url, data={**observation, "csrf": token(member)}).status_code == 403
                assert steward.post(url, data={**observation, "observed_on": "2026-12-10"}).status_code == 400
                assert steward.post(url, data={**observation, "surviving": "2"}).status_code == 400
                assert steward.post(url, data={**observation, "planting_id": 9223372036854775807}).status_code == 404
                assert steward.post(url, data=observation).status_code == 303
                assert steward.post(url, data=observation).status_code == 303
                assert steward.post(url, data={
                    **observation, "request_id": str(uuid4()), "observed_on": "2026-12-13",
                    "established": "1", "notes": "Private maintenance notes",
                }).status_code == 303
                assert owner.execute(
                    "SELECT surviving, established FROM sandbox.planting_observations ORDER BY observed_on"
                ).fetchall() == [(1, None), (1, 1)]
                assert owner.execute("SELECT sandbox.get_lot_balance(%s)", (lot_id,)).fetchone()[0] == 7
                steward_history = steward.get(url).data
                member_history = member.get(url).data
                for private in (b"Private planting site", b"Private planting notes", b"Private maintenance notes"):
                    assert private in steward_history and private not in member_history
                assert b"Established: 1" in member_history
                for sheet_url in ("/tracking", "/tracking?format=csv", "/tracking?format=print"):
                    assert visitor.get(sheet_url).location == "/login"
                for export_url in ("/tracking?format=csv", "/tracking?format=print"):
                    assert member.get(export_url).status_code == 403
                assert member.post("/tracking", data={
                    "csrf": token(member), "name": "Denied garden",
                }).status_code == 403
                assert steward.get("/tracking").status_code == 200
                assert steward.post("/tracking", data={
                    "csrf": token(steward), "name": "Pilot garden", "sheet_notes": "=Garden notes",
                }).status_code == 303
                garden_id = owner.execute(
                    "SELECT id FROM sandbox.tracking_gardens WHERE name = 'Pilot garden'"
                ).fetchone()[0]
                tracking = {
                    "csrf": token(steward), "action": "tracking", "garden_id": garden_id,
                    "reported_ecotype": "=Unverified ecotype", "tracking_notes": "Keep this row separate",
                }
                assert member.post(url, data={**tracking, "csrf": token(member)}).status_code == 403
                assert steward.post(url, data=tracking).status_code == 303
                member_sheet = member.get("/tracking", query_string={
                    "query": "Browser test species", "garden": "999999", "survival": "yes",
                })
                assert member_sheet.status_code == 200
                assert b"Planting and distribution activity" in member_sheet.data
                assert b"Planted (1 seedling)" in member_sheet.data
                assert b"Distributed (1 seedling)" in member_sheet.data
                assert b"Download CSV" not in member_sheet.data
                for private in (b"Private planting site", b"Private recipient", b"Keep this row separate",
                                b"Unverified ecotype", b"Pilot garden", b"=Garden notes"):
                    assert private not in member_sheet.data
                    search = member.get("/tracking", query_string={"query": private.decode()})
                    assert b"No tracking records match these filters." in search.data
                filters = {"garden": garden_id, "query": "Browser test species", "order": "started"}
                sheet = steward.get("/tracking", query_string=filters)
                assert sheet.status_code == 200
                assert b"Pilot garden" in sheet.data and b"Keep this row separate" in sheet.data
                assert b"Private planting site" in sheet.data and b"Private recipient" in sheet.data
                csv_response = steward.get("/tracking", query_string={**filters, "format": "csv"})
                assert csv_response.status_code == 200 and csv_response.mimetype == "text/csv"
                rows = list(csv.DictReader(StringIO(csv_response.get_data(as_text=True))))
                assert len(rows) == 3, "Expected two propagation rows and one direct lot row"
                alive = next(row for row in rows if row["Survived to planting"] == "Yes")
                assert alive["Reported ecotype"] == "'=Unverified ecotype"
                assert alive["Garden sheet notes"] == "'=Garden notes"
                assert alive["Planting and distribution destinations"].count("Private planting site") == 1
                assert sum("Private recipient" in row["Planting and distribution destinations"] for row in rows) == 2
                filtered = steward.get("/tracking", query_string={**filters, "survival": "yes", "format": "csv"})
                assert len(list(csv.DictReader(StringIO(filtered.get_data(as_text=True))))) == 1
                printed = steward.get("/tracking", query_string={**filters, "format": "print"})
                assert printed.status_code == 200 and b"Garden sheet notes" in printed.data
                assert b"Download CSV" not in printed.data
            assert visitor.get("/tools").location == "/login"
            neighbor = app.test_client()
            sign_in(neighbor, "neighbor")
            neighbor.get("/tools")
            tool = {
                "action": "register", "tag": "garden-01", "name": "Demo hand trowel",
                "storage_location": "Garden shed, shelf A", "instructions": "Brush off dirt before returning.",
            }
            assert member.post("/tools", data={**tool, "csrf": token(member)}).status_code == 403
            assert steward.post("/tools", data={**tool, "csrf": token(steward)}).status_code == 303
            assert steward.post("/tools", data={**tool, "csrf": token(steward)}).status_code == 400
            with psycopg.connect(**connection_options) as owner:
                tool_id = owner.execute("SELECT id FROM sandbox.tools WHERE tag = 'GARDEN-01'").fetchone()[0]
                assert b"Brush off dirt" in member.get("/tools?query=GARDEN-01").data
                assert b"No tools match" in member.get("/tools?query=missing").data
                checkout = {"action": "checkout", "record_id": tool_id, "borrowed_by": "forged"}
                assert member.post("/tools", data=checkout).status_code == 400
                competitors = {"member": member, "neighbor": neighbor}
                ready = Barrier(2)

                def claim(username):
                    client = competitors[username]
                    form = {**checkout, "csrf": token(client)}
                    ready.wait(timeout=5)
                    return client.post("/tools", data=form).status_code

                with ThreadPoolExecutor(max_workers=2) as pool:
                    statuses = dict(zip(competitors, pool.map(claim, competitors)))
                assert sorted(statuses.values()) == [303, 409]
                borrower = next(name for name, status in statuses.items() if status == 303)
                borrower_client = competitors[borrower]
                other_client = next(client for name, client in competitors.items() if name != borrower)
                loan_id, recorded_borrower = owner.execute(
                    "SELECT id, borrowed_by FROM sandbox.tool_loans WHERE tool_id = %s AND returned_at IS NULL",
                    (tool_id,),
                ).fetchone()
                assert recorded_borrower == borrower
                assert b"Checked out to you." in borrower_client.get("/tools").data
                assert f"Checked out to {borrower}.".encode() in steward.get("/tools").data
                assert f"Checked out to {borrower}.".encode() not in other_client.get("/tools").data
                returned = {"action": "return", "record_id": loan_id, "returned_by": "forged"}
                assert other_client.post("/tools", data={**returned, "csrf": token(other_client)}).status_code == 404
                assert borrower_client.post("/tools", data={**returned, "csrf": token(borrower_client)}).status_code == 303
                assert other_client.post("/tools", data={**checkout, "csrf": token(other_client)}).status_code == 303
                assert steward.post("/tools", data={**returned, "csrf": token(steward)}).status_code == 404
                newer_loan = owner.execute(
                    "SELECT id FROM sandbox.tool_loans WHERE tool_id = %s AND returned_at IS NULL", (tool_id,),
                ).fetchone()[0]
                assert steward.post("/tools", data={
                    **returned, "record_id": newer_loan, "csrf": token(steward),
                }).status_code == 303
                assert owner.execute(
                    "SELECT returned_by FROM sandbox.tool_loans WHERE tool_id = %s ORDER BY id", (tool_id,),
                ).fetchall() == [(borrower,), ("steward",)]
                assert member.post("/tools", data={**checkout, "csrf": token(member)}).status_code == 303
                damage_loan = owner.execute(
                    "SELECT id FROM sandbox.tool_loans WHERE tool_id = %s AND returned_at IS NULL", (tool_id,),
                ).fetchone()[0]
                damaged = {
                    "action": "return", "record_id": damage_loan, "csrf": token(member),
                    "damage_note": "Private damage details: loose handle",
                }
                assert member.post("/tools", data={**damaged, "damage_note": "x" * 1001}).status_code == 400
                assert member.post("/tools", data=damaged).status_code == 303
                assert neighbor.post("/tools", data={**checkout, "csrf": token(neighbor)}).status_code == 409
                assert b"Awaiting inspection" in neighbor.get("/tools").data
                assert b"Private damage details" not in neighbor.get("/tools").data
                assert b"Private damage details" in steward.get("/tools").data
                review = {"action": "review", "record_id": damage_loan, "review_note": "Handle inspected and secured"}
                assert member.post("/tools", data={**review, "csrf": token(member)}).status_code == 403
                steward_review = {**review, "csrf": token(steward)}
                assert steward.post("/tools", data={**steward_review, "review_note": " "}).status_code == 400
                assert steward.post("/tools", data=steward_review).status_code == 303
                assert steward.post("/tools", data=steward_review).status_code == 404
                assert neighbor.post("/tools", data={**checkout, "csrf": token(neighbor)}).status_code == 303
                assert owner.execute(
                    "SELECT returned_by, damage_note, reviewed_by, review_note FROM sandbox.tool_loans WHERE id = %s",
                    (damage_loan,),
                ).fetchone() == ("member", damaged["damage_note"], "steward", review["review_note"])
                open_loan = owner.execute(
                    "SELECT id FROM sandbox.tool_loans WHERE tool_id = %s AND returned_at IS NULL", (tool_id,),
                ).fetchone()[0]
                assert steward.post("/tools", data={
                    **returned, "record_id": open_loan, "csrf": token(steward),
                }).status_code == 303
                assert visitor.get("/divlab").location == "/login"
                assert visitor.get("/skill-share").location == "/login"
                divlab_post = {
                    "csrf": token(steward), "action": "post", "title": "Sort seed packets",
                    "description": "Help sort the fictional spring seed collection.", "area": "Community garden",
                }
                assert steward.post("/divlab", data={**divlab_post, "closes_on": "2000-01-01"}).status_code == 400
                assert steward.post("/divlab", data=divlab_post).status_code == 303
                request_id = owner.execute("SELECT id FROM sandbox.divlab_requests").fetchone()[0]
                assert visitor.get(f"/divlab?follow_up={request_id}").location == "/login"
                assert member.get("/divlab?follow_up=9223372036854775807").status_code == 404
                assert member.get(f"/divlab?follow_up={request_id}").status_code == 200
                follow_up = {**divlab_post, "title": "Store the sorted packets",
                             "parent_request_id": request_id, "csrf": token(member)}
                assert member.post("/divlab", data={**follow_up, "csrf": "invalid"}).status_code == 400
                assert member.post("/divlab", data={**follow_up, "parent_request_id": 9223372036854775807}).status_code == 404
                child_response = member.post("/divlab", data=follow_up)
                child_id = owner.execute(
                    "SELECT id FROM sandbox.divlab_requests WHERE parent_request_id = %s", (request_id,),
                ).fetchone()[0]
                assert child_response.location == f"/divlab#request-{child_id}"
                board = member.get("/divlab").data
                assert f'href="/divlab#request-{request_id}">Sort seed packets</a>'.encode() in board
                assert f'href="/divlab#request-{child_id}">Store the sorted packets</a>'.encode() in board
                offer = {"action": "offer", "request_id": request_id, "willingness": "eager"}
                assert steward.post("/divlab", data={**offer, "csrf": token(steward)}).status_code == 409
                assert member.post("/divlab", data={**offer, "csrf": token(member)}).status_code == 303
                assert member.post("/divlab", data={
                    **offer, "csrf": token(member), "willingness": "available",
                }).status_code == 303
                assert neighbor.post("/divlab", data={
                    **offer, "csrf": token(neighbor), "willingness": "backup",
                }).status_code == 303
                assert b"Can help" in member.get("/divlab").data
                member_board = member.get("/divlab").get_data(as_text=True)
                assert "neighbor · If nobody else can" not in member_board
                assert "Invite neighbor" not in member_board
                assert b"Invite neighbor" in steward.get("/divlab").data
                offers = owner.execute(
                    "SELECT volunteer, id FROM sandbox.divlab_offers WHERE request_id = %s", (request_id,),
                ).fetchall()
                assert len(offers) == 2
                assignment = {"action": "assign", "request_id": request_id, "offer_id": dict(offers)["member"]}
                assert neighbor.post("/divlab", data={**assignment, "csrf": token(neighbor)}).status_code == 404
                assert steward.post("/divlab", data={**assignment, "csrf": token(steward)}).status_code == 303
                assert b"You have a Divlab invitation" in member.get("/notifications").data
                assert b"You have a Divlab invitation" not in neighbor.get("/notifications").data
                assert steward.post("/divlab", data={**assignment, "csrf": token(steward)}).status_code == 404
                assert b"Accept invitation" in member.get("/divlab").data
                assert b"Accept invitation" not in neighbor.get("/divlab").data
                neighbor_invite = {**assignment, "offer_id": dict(offers)["neighbor"], "csrf": token(steward)}
                assert steward.post("/divlab", data=neighbor_invite).status_code == 404
                def participation_action(client, action, **data):
                    return client.post("/divlab", data={"csrf": token(client), "request_id": request_id,
                                                      "action": action, **data})

                assert participation_action(neighbor, "accept", offer_id=assignment["offer_id"]).status_code == 409
                assert participation_action(member, "complete").status_code == 409
                assert participation_action(member, "accept").status_code == 303
                assert participation_action(member, "accept").status_code == 409
                assert member.post("/account", data={
                    "csrf": token(member), "action": "preferences", "messages": "on", "divlab": "on",
                    "divlab_updates": "on", "divlab_reports": "on",
                }).status_code == 303
                assert participation_action(neighbor, "more_help").status_code == 409
                assert participation_action(steward, "more_help").status_code == 303
                assert steward.post("/divlab", data=neighbor_invite).status_code == 303
                assert participation_action(neighbor, "accept").status_code == 303
                assert b"2 confirmed of 2 places" in steward.get("/divlab").data
                assert participation_action(neighbor, "withdraw").status_code == 303
                assert b"1 confirmed of 2 places" in steward.get("/divlab").data
                assert participation_action(member, "complete", completion_note="Private completion detail").status_code == 303
                assert b"Private completion detail" in steward.get("/divlab").data
                assert b"Private completion detail" not in neighbor.get("/divlab").data
                assert participation_action(member, "withdraw").status_code == 409
                assert participation_action(steward, "more_help").status_code == 303
                updates = member.get("/notifications").data
                assert updates.count(b"Divlab request needs more help") == 1
                assert b"You offered help on this request and opted in to request updates." in updates
                assert b"Divlab request needs more help" not in neighbor.get("/notifications").data
                closed = {"action": "close", "request_id": request_id, "report_back": "Packets sorted."}
                assert member.post("/divlab", data={**closed, "csrf": token(member)}).status_code == 404
                assert steward.post("/divlab", data={**closed, "csrf": token(steward)}).status_code == 303
                assert owner.execute("""
                    SELECT child.closed_at, parent.closed_at IS NOT NULL
                    FROM sandbox.divlab_requests child JOIN sandbox.divlab_requests parent
                    ON child.parent_request_id = parent.id WHERE child.id = %s
                """, (child_id,)).fetchone() == (None, True)
                assert b"You offered help on this request and opted in to Report Backs." in member.get("/notifications").data
                assert b"Divlab Report Back published" not in neighbor.get("/notifications").data
                assert b"Packets sorted." in neighbor.get("/divlab").data
                report = f"/divlab/{request_id}/report"
                contribution = {"action": "save", "audience": "participants", "body": "Private report detail"}
                assert visitor.get(report).location == "/login"
                assert neighbor.post(report, data={**contribution, "csrf": token(neighbor)}).status_code == 403
                assert member.post(report, data={**contribution, "csrf": token(member)}).status_code == 303
                assert b"Private report detail" in steward.get(report).data
                assert b"Private report detail" not in neighbor.get(report).data
                assert member.post(report, data={
                    **contribution, "csrf": token(member), "audience": "members",
                }).status_code == 303
                assert b"Private report detail" in neighbor.get(report).data
                assert member.post(report, data={"action": "redact", "csrf": token(member)}).status_code == 303
                assert b"Private report detail" not in neighbor.get(report).data

                projects = steward.post("/projects", data={
                    "csrf": token(steward), "title": "Garden test project", "description": "Private fixture",
                })
                assert projects.status_code == 303
                project_url = projects.location

                def project_action(client, action, **data):
                    return client.post(project_url, data={"csrf": token(client), "action": action, **data})

                assert member.get(project_url).status_code == 404
                assert project_action(steward, "add_member", target="member").status_code == 303
                assert project_action(steward, "add_member", target="neighbor").status_code == 303
                assert project_action(member, "post", body="First private update").status_code == 303
                assert b"New project update" not in neighbor.get("/notifications").data
                assert project_action(steward, "notification_preferences", notify_updates="on").status_code == 303
                assert project_action(member, "notification_preferences", notify_replies="on").status_code == 303
                assert project_action(member, "post", body="Second private update").status_code == 303
                update_id = owner.execute("SELECT max(id) FROM sandbox.project_posts").fetchone()[0]
                assert b"You follow updates in this project." in steward.get("/notifications").data
                assert b"Second private update" not in steward.get("/notifications").data
                assert b"New project update" not in neighbor.get("/notifications").data
                assert project_action(steward, "post", target=update_id, body="Private reply").status_code == 303
                assert b"Reply to your project update" in member.get("/notifications").data
                assert b"Private reply" not in member.get("/notifications").data
                assert b"Private reply" in member.get(project_url).data

                project_lot = owner.execute("SELECT min(id) FROM sandbox.seed_lots").fetchone()[0]
                assert project_action(member, "link_seed_lot", target=project_lot).status_code == 403
                assert project_action(steward, "link_seed_lot", target=project_lot).status_code == 303
                assert project_action(steward, "link_tool", target=tool_id).status_code == 303
                assert project_action(steward, "link_tool", target=9223372036854775807).status_code == 400
                project_page = member.get(project_url).data
                assert f'/lots/{project_lot}'.encode() in project_page
                assert f'#tool-{tool_id}'.encode() in project_page
                assert project_action(steward, "unlink_tool", target=tool_id).status_code == 303
                assert f'#tool-{tool_id}'.encode() not in member.get(project_url).data
                assert project_action(steward, "archive").status_code == 303
                assert project_action(member, "post", body="No archived writes").status_code == 400
                assert project_action(steward, "remove_member", target="member").status_code == 303
                assert member.get(project_url).status_code == 404
                assert b"Reply to your project update" not in member.get("/notifications").data
                print("PASS: project notifications, resource links, membership revocation and Report Back privacy", flush=True)
                assert steward.post("/divlab", data={**divlab_post, "title": "Label garden tools"}).status_code == 303
                category = {"action": "add_category", "category_name": "Garden delivery"}
                assert member.post("/divlab", data={**category, "csrf": token(member)}).status_code == 403
                assert steward.post("/divlab", data={**category, "csrf": token(steward)}).status_code == 303
                assert steward.post("/divlab", data={
                    **category, "csrf": token(steward), "category_name": "garden delivery",
                }).status_code == 400
                timing = owner.execute("""
                    SELECT to_char(clock_timestamp() AT TIME ZONE 'America/Chicago' + interval '2 days', 'YYYY-MM-DD"T"HH24:MI'),
                           to_char(clock_timestamp() AT TIME ZONE 'America/Chicago' + interval '3 days', 'YYYY-MM-DD"T"HH24:MI')
                """).fetchone()
                detailed = {**divlab_post, "title": "Deliver garden supplies", "expires": timing[0], "desired": timing[1],
                            "categories": ["Garden delivery", "Transportation"], "urgency": "urgent",
                            "participant_limit": "3", "exchange_details": "Tool access in exchange"}
                subscriptions = {"csrf": token(member), "action": "preferences", "divlab": "on",
                                 "divlab_categories": ["Garden delivery", "Transportation"]}
                assert member.post("/account", data={**subscriptions, "divlab_categories": ["Missing"]}).status_code == 400
                assert member.post("/account", data=subscriptions).status_code == 303
                for invalid in ({"categories": ["Not configured"]}, {"participant_limit": "0"},
                                {"expires": "2000-01-01T12:00"}, {"desired": timing[0], "expires": timing[1]}):
                    assert steward.post("/divlab", data={**detailed, **invalid}).status_code == 400
                assert steward.post("/divlab", data=detailed).status_code == 303
                inbox = member.get("/notifications").data
                assert inbox.count(b"New Divlab request") == 1
                assert b"You follow: Garden delivery, Transportation" in inbox
                assert b"New Divlab request" not in neighbor.get("/notifications").data
                assert member.post("/account", data={**subscriptions, "divlab_categories": []}).status_code == 303
                assert steward.post("/divlab", data={**detailed, "title": "Another delivery"}).status_code == 303
                assert member.get("/notifications").data.count(b"New Divlab request") == 1
                assert member.post("/divlab", data={
                    "csrf": token(member), "action": "add_topic", "kind": "skill", "topic_name": "Unauthorized",
                }).status_code == 403
                assert steward.post("/divlab", data={
                    "csrf": token(steward), "action": "add_topic", "kind": "skill", "topic_name": "Seed sorting",
                }).status_code == 303
                topic_ids = dict(owner.execute(
                    "SELECT name, id FROM sandbox.divlab_topics WHERE name IN ('Seed sorting', 'Mobile County')",
                ).fetchall())
                assert member.post("/account", data={
                    **subscriptions, "divlab_topics": ["999999"],
                }).status_code == 400
                assert member.post("/account", data={
                    **subscriptions, "divlab_topics": list(topic_ids.values()),
                }).status_code == 303
                assert neighbor.post("/account/profile", data={
                    "csrf": token(neighbor), "interests": "Seed sorting", "operating_area": "Mobile County",
                }).status_code == 303
                targeted = {**detailed, "title": "Sort seeds in Mobile County", "divlab_topics": list(topic_ids.values())}
                assert steward.post("/divlab", data={**targeted, "divlab_topics": ["999999"]}).status_code == 400
                assert steward.post("/divlab", data=targeted).status_code == 303
                inbox = member.get("/notifications").data
                assert inbox.count(b"New Divlab request") == 2
                assert b"Garden delivery, Service area: Mobile County, Skill: Seed sorting, Transportation" in inbox
                assert b"New Divlab request" not in neighbor.get("/notifications").data
                assert neighbor.post("/account", data={
                    "csrf": token(neighbor), "action": "preferences", "divlab_topics": [topic_ids["Mobile County"]],
                }).status_code == 303
                assert steward.post("/divlab", data={
                    **targeted, "title": "An area-only match", "categories": [],
                    "divlab_topics": [topic_ids["Mobile County"]],
                }).status_code == 303
                assert b"You follow: Service area: Mobile County" in neighbor.get("/notifications").data
                filtered = member.get("/divlab", query_string={"category": "Garden delivery"}).data
                assert b"Deliver garden supplies" in filtered and b"Label garden tools" not in filtered
                assert b"Participation limit: 3" in filtered and b"Tool access in exchange" in filtered
                timed_id = owner.execute(
                    "SELECT id FROM sandbox.divlab_requests WHERE title = 'Deliver garden supplies'",
                ).fetchone()[0]
                assert member.post("/divlab", data={**offer, "request_id": timed_id, "csrf": token(member)}).status_code == 303
                timed_offer = owner.execute(
                    "SELECT id FROM sandbox.divlab_offers WHERE request_id = %s AND volunteer = 'member'", (timed_id,),
                ).fetchone()[0]
                assert neighbor.post("/divlab", data={**offer, "request_id": timed_id, "csrf": token(neighbor)}).status_code == 303
                timed_neighbor = owner.execute(
                    "SELECT id FROM sandbox.divlab_offers WHERE request_id = %s AND volunteer = 'neighbor'", (timed_id,),
                ).fetchone()[0]
                assert steward.post("/divlab", data={
                    **assignment, "request_id": timed_id, "offer_id": timed_neighbor, "csrf": token(steward),
                }).status_code == 303
                assert neighbor.post("/divlab", data={
                    "action": "decline", "request_id": timed_id, "csrf": token(neighbor),
                }).status_code == 303
                assert b"Declined" in steward.get("/divlab", query_string={"category": "Garden delivery"}).data
                owner.execute(
                    "UPDATE sandbox.divlab_requests SET expires_at = clock_timestamp() - interval '1 second' WHERE id = %s",
                    (timed_id,),
                )
                owner.commit()
                assert b"Expired" in member.get("/divlab", query_string={"category": "Garden delivery"}).data
                assert member.post("/divlab", data={**offer, "request_id": timed_id, "csrf": token(member)}).status_code == 409
                assert steward.post("/divlab", data={
                    **assignment, "request_id": timed_id, "offer_id": timed_offer, "csrf": token(steward),
                }).status_code == 404

                skill = {
                    "action": "publish", "skill": "Hand tool care", "description": "I can show basic cleaning.",
                }
                assert member.post("/skill-share", data=skill).status_code == 400
                assert member.post("/skill-share", data={**skill, "csrf": token(member)}).status_code == 303
                assert member.post("/skill-share", data={
                    **skill, "skill": "hand tool care", "csrf": token(member),
                }).status_code == 303
                assert b"Hand tool care" in neighbor.get("/skill-share?query=cleaning").data
                assert b"No skills match" in neighbor.get("/skill-share?query=carpentry").data
                skill_id = owner.execute("SELECT id FROM sandbox.skill_share_entries").fetchone()[0]
                hide = {"action": "hide", "entry_id": skill_id}
                assert steward.post("/skill-share", data={**hide, "csrf": token(steward)}).status_code == 404
                assert member.post("/skill-share", data={**hide, "csrf": token(member)}).status_code == 303
                assert b"Relist Hand tool care" in member.get("/skill-share").data
                assert b"Hand tool care" not in neighbor.get("/skill-share").data
                assert member.post("/skill-share", data={**skill, "csrf": token(member)}).status_code == 303
                assert b"Hand tool care" in neighbor.get("/skill-share").data
            assert steward.post("/logout", data={"csrf": token(steward)}).status_code == 303
            assert steward.get("/inventory").location == "/login"
    print("PASS: seed lifecycle, tool lending, Divlab handoff and Skill Share ownership")
