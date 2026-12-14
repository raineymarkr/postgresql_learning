"""Authenticated browser intake for a dedicated single-group database."""

from datetime import date, timedelta
import os
import secrets
from uuid import UUID, uuid4

from flask import Flask, Response, abort, flash, g, redirect, render_template, request, session, url_for
from projects import change_project, create_project, list_projects, read_project
from report_backs import change_report, read_report
from divlab_topics import add_topic, list_topics
from psycopg import Error, errors
from werkzeug.security import check_password_hash, generate_password_hash

from intake import create_seed_lot, create_species, list_species
from distribution import record_allocation
from inventory import get_lot_history, list_lots, record_correction
from propagation import record_outcome, start_batch
from planting import record_observation
from tracking import COLUMNS, MEMBER_COLUMNS, list_gardens, read_tracking_sheet, save_garden, sheet_csv, update_lot_tracking
from tool_library import ToolUnavailable, catalog, checkout_tool, clear_damage_hold, register_tool, return_tool
from divlab import (
    PARTICIPATION, TRANSITIONS, WILLINGNESS, add_category, assign_offer, categories,
    close_request, offer_help, post_request, request_board, request_heading, request_more_help, respond_to_offer,
)
from skill_share import hide_entry, list_entries, save_entry
from profiles import DAYS, FIELDS, TEXT_LIMITS, read_profile, save_profile
from accounts import (
    REGISTRATION_PASSWORD_MINIMUM,
    bootstrap_accounts, change_password, find_account, issue_invite, issue_recovery,
    list_accounts, recover_password, register_account, set_access,
)
from avatars import MAX_UPLOAD, load_avatar, normalize_avatar, save_avatar
from communications import (
    conversation, conversation_settings, header_activity, inbox, mark_messages_read, mark_notifications_read,
    message_recipients, moderation_queue, notification_feed, preferences, report_message, resolve_report,
    save_preferences, send_message, set_conversation_control, unread_count,
)


def _whole_number(value: str, label: str, *, optional: bool = False) -> int | None:
    if optional and not value.strip():
        return None
    try:
        return int(value)
    except ValueError:
        raise ValueError(f"Enter a whole number for {label}.") from None


def _record_id(value: str) -> int:
    record_id = _whole_number(value, "record ID")
    if not 1 <= record_id <= 2**63 - 1:
        abort(404)
    return record_id


def create_app(*, production_host: str | None = None, mount: str = "") -> Flask:
    app = Flask(__name__)
    secret = os.environ["SEEDBANK_SESSION_KEY"]
    if len(secret) < 32:
        raise ValueError("Configure a session key of at least 32 characters.")
    bootstrap_accounts(os.environ.get("SEEDBANK_ACCOUNTS_FILE"))
    dummy_hash = generate_password_hash(secrets.token_urlsafe(32))
    app.config.update(
        SECRET_KEY=secret,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("SEEDBANK_LOCAL_HTTP") != "1",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        MAX_CONTENT_LENGTH=16 * 1024,
    )
    if production_host:
        app.config.update(
            DEBUG=False,
            APPLICATION_ROOT=mount or "/",
            PREFERRED_URL_SCHEME="https",
            SERVER_NAME=production_host,
            TRUSTED_HOSTS=[production_host],
            SESSION_COOKIE_NAME="deowning_session",
            SESSION_COOKIE_PATH=f"{mount}/",
            SESSION_COOKIE_SECURE=True,
        )

    @app.before_request
    def verify_form_token():
        if request.method == "POST":
            if request.endpoint == "update_avatar":
                request.max_content_length = MAX_UPLOAD + 16 * 1024
            expected = session.get("csrf")
            submitted = request.form.get("csrf", "")
            if not expected or not secrets.compare_digest(expected.encode(), submitted.encode()):
                abort(400, "Invalid or expired form. Reopen the page and try again.")

    @app.before_request
    def load_account():
        g.account = None
        username = session.get("username")
        if username and request.endpoint not in {"static", "logout"}:
            account = find_account(username)
            if account and account["enabled"] and account["auth_version"] == session.get("auth_version"):
                g.account = account
            else:
                session.clear()

    @app.errorhandler(Error)
    def database_unavailable(_error):
        return "The database is unavailable. Try again shortly.", 503

    @app.after_request
    def protect_response(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; img-src 'self'; connect-src 'self'; style-src 'self'; script-src 'self'; form-action 'self'; "
            "frame-ancestors 'none'; base-uri 'none'"
        )
        return response

    def page(template="intake.html", **context):
        activity = header_activity(g.account["username"]) if context.get("authenticated") else {}
        return render_template(template, csrf=session.setdefault("csrf", secrets.token_urlsafe(32)),
                               header_activity=activity, **context)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "GET":
            return page()
        username = request.form.get("username", "").strip()
        account = find_account(username)
        password_hash = account["password_hash"] if account else dummy_hash
        if not check_password_hash(password_hash, request.form.get("password", "")) or not account or not account["enabled"]:
            return page(error="Username or password not recognized."), 401
        session.clear()
        session["username"] = username
        session["auth_version"] = account["auth_version"]
        session.permanent = True
        return redirect(url_for("home"), 303)

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"), 303)

    @app.route("/", methods=["GET", "POST"])
    def home():
        if request.method == "POST":
            return intake()  # Accept already-open inventory forms from the old homepage.
        return page("home.html", authenticated=bool(g.account))

    @app.get("/account/activity")
    def account_activity():
        if not g.account:
            abort(401)
        return header_activity(g.account["username"])

    @app.route("/recover", methods=["GET", "POST"])
    def recover():
        if g.account:
            return redirect(url_for("account_settings"), 303)
        if request.method == "POST":
            form = request.form
            try:
                recover_password(form.get("username", ""), form.get("code", ""), form.get("password", ""),
                                 form.get("confirmation", ""))
            except ValueError as error:
                return page("recover.html", error=str(error), username=form.get("username", "")), 400
            session.clear()
            flash("Password reset. Sign in with your new password.")
            return redirect(url_for("login"), 303)
        return page("recover.html")

    @app.route("/messages", methods=["GET", "POST"])
    def messages():
        if not g.account:
            return redirect(url_for("login"), 303)
        username = g.account["username"]
        error = None
        draft = ""
        peer = request.args.get("with", "")
        before = None
        if request.args.get("before"):
            try:
                before = _record_id(request.args["before"])
            except ValueError:
                abort(404)
        if request.method == "POST":
            peer, draft = request.form.get("recipient", ""), request.form.get("body", "")
            action = request.form.get("action", "send")
            try:
                if action in {"mute", "unmute", "block", "unblock"}:
                    set_conversation_control(g.account, peer, action)
                elif action == "report":
                    peer = report_message(username, _record_id(request.form.get("id", "")),
                                          request.form.get("reason", ""))
                    if not peer:
                        abort(404)
                    flash("Message reported to stewards.")
                elif action == "send":
                    send_message(g.account, peer, draft)
                else:
                    abort(400)
            except ValueError as exc:
                error = str(exc)
            except PermissionError:
                abort(403)
            else:
                return redirect(url_for("messages", **{"with": peer}), 303)
        peers = inbox(username)
        recipients = message_recipients(username)
        available = {row["username"] for row in recipients}
        if peer and peer not in available and not any(row["peer"] == peer for row in peers):
            if error is None:
                abort(404)
            peer = ""
        entries = conversation(username, peer, before) if peer else []
        if request.method == "GET":
            mark_messages_read(username, [entry["id"] for entry in entries[:50]])
        settings, can_message = conversation_settings(username, peer) if peer else ({}, False)
        return page("messages.html", authenticated=True, error=error, draft=draft,
                    peers=peers, recipients=recipients, peer=peer, settings=settings,
                    can_reply=peer in available and can_message,
                    entries=reversed(entries[:50]), older=entries[49]["id"] if len(entries) > 50 else None,
                    showing_older=before is not None), 400 if error else 200

    @app.route("/message-reports", methods=["GET", "POST"])
    def message_reports():
        if not g.account:
            return redirect(url_for("login"), 303)
        if g.account["role"] != "steward":
            abort(403)
        if request.method == "POST":
            try:
                report_id = _record_id(request.form.get("id", ""))
            except ValueError:
                abort(404)
            if not resolve_report(g.account["username"], report_id):
                abort(404)
            return redirect(url_for("message_reports"), 303)
        return page("message_reports.html", authenticated=True, reports=moderation_queue())

    @app.route("/notifications", methods=["GET", "POST"])
    def notifications():
        if not g.account:
            return redirect(url_for("login"), 303)
        username = g.account["username"]
        if request.method == "POST":
            action = request.form.get("action")
            if action == "read_all":
                mark_notifications_read(username)
            elif action == "read":
                try:
                    notification_id = _record_id(request.form.get("id", ""))
                except ValueError:
                    abort(404)
                if not mark_notifications_read(username, notification_id):
                    abort(404)
            else:
                abort(400)
            return redirect(url_for("notifications"), 303)
        return page("notifications.html", authenticated=True, alerts=notification_feed(username),
                    unread=unread_count(username))

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if g.account:
            return redirect(url_for("account_settings"), 303)
        if request.method == "POST":
            form = request.form
            try:
                register_account(form.get("invite", ""), form.get("username", ""),
                                 form.get("password", ""), form.get("confirmation", ""))
            except ValueError as error:
                return page("registration.html", error=str(error), username=form.get("username", ""),
                            password_minimum=REGISTRATION_PASSWORD_MINIMUM), 400
            flash("Account created. Sign in with your new username and password.")
            return redirect(url_for("login"), 303)
        return page("registration.html", password_minimum=REGISTRATION_PASSWORD_MINIMUM)

    @app.route("/account/profile", methods=["GET", "POST"])
    def edit_profile():
        if not g.account:
            return redirect(url_for("login"), 303)
        username = g.account["username"]
        error = None
        if request.method == "POST":
            try:
                save_profile(g.account, request.form)
            except ValueError as exc:
                error = str(exc)
            except PermissionError:
                abort(403)
            else:
                flash("Profile saved.")
                return redirect(url_for("edit_profile"), 303)
        return page("profile_edit.html", authenticated=True, profile=read_profile(username, username),
                    fields=FIELDS, text_limits=TEXT_LIMITS, days=DAYS, error=error), 400 if error else 200

    @app.get("/members/<username>")
    def member_profile(username):
        if not g.account:
            return redirect(url_for("login"), 303)
        profile = read_profile(username, g.account["username"])
        if profile is None:
            abort(404)
        return page("profile_view.html", authenticated=True, profile=profile, fields=FIELDS, days=DAYS)

    @app.route("/account", methods=["GET", "POST"])
    def account_settings():
        if not g.account:
            return redirect(url_for("login"), 303)
        error = None
        if request.method == "POST":
            form = request.form
            if form.get("action") == "preferences":
                try:
                    save_preferences(g.account["username"], "messages" in form, "divlab" in form,
                                     updates="divlab_updates" in form, reports="divlab_reports" in form,
                                     categories=form.getlist("divlab_categories"), topics=form.getlist("divlab_topics"))
                except ValueError as exc:
                    return page("account.html", authenticated=True, error=str(exc),
                                prefs=preferences(g.account["username"])), 400
                flash("Notification preferences saved.")
                return redirect(url_for("account_settings", _anchor="notification-settings"), 303)
            try:
                change_password(g.account, form.get("current_password", ""),
                                form.get("password", ""), form.get("confirmation", ""))
            except ValueError as exc:
                error = str(exc)
            except PermissionError:
                session.clear()
                return redirect(url_for("login"), 303)
            else:
                session.clear()
                flash("Password changed. Sign in again with your new password.")
                return redirect(url_for("login"), 303)
        return page("account.html", authenticated=True, error=error,
                    prefs=preferences(g.account["username"])), 400 if error else 200

    @app.get("/account/avatar")
    def account_avatar():
        if not g.account:
            abort(404)
        avatar = load_avatar(g.account["username"])
        if not avatar or avatar["avatar_png"] is None:
            abort(404)
        return Response(avatar["avatar_png"], mimetype="image/png")

    @app.post("/account/avatar")
    def update_avatar():
        if not g.account:
            return redirect(url_for("login"), 303)
        try:
            image = None
            if request.form.get("action") != "remove":
                upload = request.files.get("avatar")
                if not upload or not upload.filename:
                    raise ValueError("Choose a profile picture first.")
                image = normalize_avatar(upload.stream)
            save_avatar(g.account, image)
        except ValueError as exc:
            return page("account.html", authenticated=True, error=str(exc),
                        prefs=preferences(g.account["username"])), 400
        except PermissionError:
            session.clear()
            return redirect(url_for("login"), 303)
        flash("Profile picture updated." if image else "Profile picture removed.")
        return redirect(url_for("account_settings", _anchor="profile-picture"), 303)

    @app.route("/accounts", methods=["GET", "POST"])
    def manage_accounts():
        if not g.account:
            return redirect(url_for("login"), 303)
        if g.account["role"] != "steward":
            abort(403)
        error, code, recovery_code, recipient = None, None, None, None
        if request.method == "POST":
            form = request.form
            try:
                if form.get("action") == "invite":
                    code = issue_invite(g.account)
                elif form.get("action") == "recovery":
                    recipient = form.get("username", "")
                    recovery_code = issue_recovery(g.account, recipient)
                elif form.get("action") == "access":
                    set_access(g.account, form.get("username", ""), form.get("role", ""), form.get("enabled", ""))
                    flash("Account access saved.")
                    return redirect(url_for("manage_accounts"), 303)
                else:
                    abort(400)
            except PermissionError:
                abort(403)
            except ValueError as exc:
                error = str(exc)
        return page("manage_accounts.html", authenticated=True, accounts=list_accounts(),
                    error=error, code=code, recovery_code=recovery_code, recipient=recipient), 400 if error else 200

    @app.route("/divlab/<int:request_id>/report", methods=["GET", "POST"])
    def divlab_report(request_id):
        if not g.account:
            return redirect(url_for("login"), 303)
        username = g.account["username"]
        report = read_report(request_id, username)
        if not report:
            abort(404)
        error = None
        if request.method == "POST":
            try:
                change_report(request_id, username, request.form.get("action", ""),
                              request.form.get("body", ""), request.form.get("audience", "participants"))
            except PermissionError:
                abort(403)
            except ValueError as exc:
                error = str(exc)
            else:
                return redirect(url_for("divlab_report", request_id=request_id), 303)
        return page("report_back.html", authenticated=True, report=report, error=error), 400 if error else 200

    @app.route("/projects", methods=["GET", "POST"])
    def project_index():
        if not g.account:
            return redirect(url_for("login"), 303)
        username = g.account["username"]
        error = None
        if request.method == "POST":
            try:
                project_id = create_project(username, request.form.get("title", ""), request.form.get("description", ""))
            except ValueError as exc:
                error = str(exc)
            else:
                return redirect(url_for("project_detail", project_id=project_id), 303)
        return page("projects.html", authenticated=True, projects=list_projects(username), error=error), 400 if error else 200

    @app.route("/projects/<int:project_id>", methods=["GET", "POST"])
    def project_detail(project_id):
        if not g.account:
            return redirect(url_for("login"), 303)
        username = g.account["username"]
        if not 1 <= project_id <= 2**63 - 1:
            abort(404)
        error = None
        if request.method == "POST":
            form = request.form
            action = form.get("action", "")
            try:
                target = form.get("target", "").strip()
                if action in {"redact", "link_request", "link_seed_lot", "link_tool", "unlink_seed_lot", "unlink_tool"} or (
                    action == "post" and target
                ):
                    target = _record_id(target)
                if not change_project(project_id, username, action, target=target or None, body=form.get("body", ""),
                                      updates="notify_updates" in form, replies="notify_replies" in form):
                    abort(404)
            except PermissionError:
                abort(403)
            except ValueError as exc:
                error = str(exc)
            else:
                return redirect(url_for("project_detail", project_id=project_id), 303)
        project = read_project(project_id, username)
        if not project:
            abort(404)
        replies = {}
        updates = []
        for post in project["posts"]:
            if post["parent_id"] is None:
                updates.append(post)
            else:
                replies.setdefault(post["parent_id"], []).append(post)
        return page("project.html", authenticated=True, project=project, updates=updates,
                    replies=replies, error=error), 400 if error else 200

    @app.route("/divlab", methods=["GET", "POST"])
    def divlab():
        username = session.get("username")
        if not g.account:
            return redirect(url_for("login"), 303)
        error, status = None, 200
        parent = None
        if request.method == "POST":
            form = request.form
            action = form.get("action")
            try:
                if action == "post":
                    raw_parent = form.get("parent_request_id", "")
                    if raw_parent:
                        parent = request_heading(_record_id(raw_parent))
                        if parent is None:
                            abort(404, "The original request does not exist.")
                    last_day = form.get("closes_on", "").strip()
                    try:
                        closes_on = date.fromisoformat(last_day) if last_day else None
                    except ValueError:
                        raise ValueError("Enter a valid last day to offer help.") from None
                    posted_id = post_request(username, form.get("title", ""), form.get("description", ""),
                                 form.get("area", ""), closes_on, tags=form.getlist("categories"),
                                 expires=form.get("expires", ""), desired=form.get("desired", ""),
                                 urgency=form.get("urgency", "normal"), limit=form.get("participant_limit", ""),
                                 exchange=form.get("exchange_details", ""),
                                 parent_request_id=parent["id"] if parent else None,
                                 topics=form.getlist("divlab_topics"))
                    flash("Follow-up posted." if parent else "Request posted.")
                    return redirect(url_for("divlab", _anchor=f"request-{posted_id}"), 303)
                elif action == "add_category":
                    if g.account["role"] != "steward":
                        abort(403)
                    add_category(form.get("category_name", ""))
                    message = "Category added."
                elif action == "add_topic":
                    if g.account["role"] != "steward":
                        abort(403)
                    add_topic(form.get("kind", ""), form.get("topic_name", ""))
                    message = "Notification topic added."
                elif action == "offer":
                    if not offer_help(_record_id(form.get("request_id", "")), username, form.get("willingness", "")):
                        abort(409, "You cannot offer help on this request.")
                    message = "Your offer was saved."
                elif action == "assign":
                    if not assign_offer(_record_id(form.get("request_id", "")),
                                        _record_id(form.get("offer_id", "")), username):
                        abort(404)
                    message = "Invitation sent. The volunteer must confirm."
                elif action in TRANSITIONS:
                    if not respond_to_offer(_record_id(form.get("request_id", "")), username,
                                            action, form.get("completion_note", "")):
                        abort(409, "That participation change is not available.")
                    message = "Participation updated."
                elif action == "more_help":
                    if not request_more_help(_record_id(form.get("request_id", "")), username):
                        abort(409, "This request cannot add another place.")
                    message = "One more volunteer place is available."
                elif action == "close":
                    if not close_request(_record_id(form.get("request_id", "")), username, form.get("report_back", "")):
                        abort(404)
                    message = "Request closed."
                else:
                    abort(400)
            except ValueError as exc:
                error, status = str(exc), 400
            except Error:
                abort(503, "The request change could not be confirmed. Check the board before retrying.")
            else:
                flash(message)
                return redirect(url_for("divlab"), 303)
        try:
            if request.method == "GET" and request.args.get("follow_up"):
                try:
                    parent = request_heading(_record_id(request.args["follow_up"]))
                except ValueError:
                    abort(404)
                if parent is None:
                    abort(404)
            available_categories = categories()
            selected_category = request.args.get("category", "")
            if selected_category and selected_category not in available_categories:
                abort(400, "Choose a category from the list.")
            requests = request_board(username, selected_category)
        except Error:
            abort(503, "Divlab is unavailable. Check that the development database is upgraded.")
        return page("divlab.html", authenticated=True, requests=requests,
                    willingness=WILLINGNESS, error=error, categories=available_categories,
                    selected_category=selected_category, participation=PARTICIPATION, parent=parent,
                    topics=list_topics()), status

    @app.route("/skill-share", methods=["GET", "POST"])
    def skill_share():
        username = session.get("username")
        if not g.account:
            return redirect(url_for("login"), 303)
        query = request.args.get("query", "").strip()[:120]
        error, status = None, 200
        if request.method == "POST":
            form = request.form
            try:
                if form.get("action") == "publish":
                    save_entry(username, form.get("skill", ""), form.get("description", ""))
                    message = "Skill listed for members."
                elif form.get("action") == "hide":
                    if not hide_entry(_record_id(form.get("entry_id", "")), username):
                        abort(404)
                    message = "Skill hidden from the directory."
                else:
                    abort(400)
            except ValueError as exc:
                error, status = str(exc), 400
            except Error:
                abort(503, "The skill change could not be confirmed. Check the directory before retrying.")
            else:
                flash(message)
                return redirect(url_for("skill_share"), 303)
        try:
            entries = list_entries(username, query)
        except Error:
            abort(503, "Skill Share is unavailable. Check that the development database is upgraded.")
        return page("skill_share.html", authenticated=True, entries=entries, query=query, error=error), status

    @app.route("/tools", methods=["GET", "POST"])
    def tools():
        username = session.get("username")
        account = g.account
        if not account:
            return redirect(url_for("login"), 303)
        steward = account["role"] == "steward"
        query = request.args.get("query", "").strip()[:200]
        error, status = None, 200
        if request.method == "POST":
            form = request.form
            action = form.get("action")
            try:
                if action == "register":
                    if not steward:
                        abort(403)
                    register_tool(form.get("tag", ""), form.get("name", ""),
                                  form.get("storage_location", ""), form.get("instructions", ""))
                    message = "Tool registered."
                elif action in ("checkout", "return", "review"):
                    if action == "review" and not steward:
                        abort(403)
                    record_id = _whole_number(form.get("record_id", ""), "record ID")
                    if not 1 <= record_id <= 2**63 - 1:
                        abort(404)
                    if action == "checkout":
                        checkout_tool(record_id, username)
                        message = "Tool checked out to you."
                    elif action == "return":
                        damage_note = form.get("damage_note", "").strip()
                        if not return_tool(record_id, username, steward=steward, damage_note=damage_note):
                            abort(404)
                        message = "Tool returned and flagged for review." if damage_note else "Tool returned."
                    else:
                        if not clear_damage_hold(record_id, username, form.get("review_note", "")):
                            abort(404)
                        message = "Review recorded. The tool is available again."
                else:
                    abort(400)
            except ToolUnavailable as exc:
                error, status = str(exc), 409
            except ValueError as exc:
                error, status = str(exc), 400
            except errors.ForeignKeyViolation:
                abort(404)
            except Error:
                app.logger.error("Database error in tool lending")
                error, status = "This change could not be confirmed. Check the tool status before retrying.", 503
            else:
                flash(message)
                return redirect(url_for("tools", query=query) if query else url_for("tools"), 303)
        try:
            items = catalog(username, steward=steward, query=query)
        except Error:
            abort(503, "The tool catalog is unavailable. Check that the development database is upgraded.")
        return page("tools.html", authenticated=True, steward=steward,
                    items=items, query=query, error=error), status

    @app.route("/tracking", methods=["GET", "POST"])
    def tracking_sheet():
        account = g.account
        if not account:
            return redirect(url_for("login"), 303)
        steward = account["role"] == "steward"
        output = request.args.get("format")
        if not steward and (request.method == "POST" or output in ("csv", "print")):
            abort(403)
        error = None
        status = 200
        if request.method == "POST":
            try:
                save_garden(request.form.get("name", ""), request.form.get("sheet_notes", ""))
            except ValueError as exc:
                error, status = str(exc), 400
            except Error:
                app.logger.error("Database error while saving garden sheet notes")
                error, status = "Garden notes could not be saved.", 503
            else:
                flash("Garden notes saved.")
                return redirect(url_for("tracking_sheet"), 303)
        filters = {
            "garden": request.args.get("garden", "") if steward else "",
            "query": request.args.get("query", "").strip()[:200],
            "survival": request.args.get("survival", ""),
            "order": request.args.get("order", "name"),
        }
        if filters["survival"] not in ("", "yes", "no", "unknown") or filters["order"] not in ("name", "started", "collected"):
            abort(400)
        try:
            rows, gardens = read_tracking_sheet(**filters, include_private=steward)
        except Error:
            abort(503, "Tracking records are unavailable.")
        if output == "csv":
            return Response(
                sheet_csv(rows), content_type="text/csv; charset=utf-8",
                headers={"Content-Disposition": 'attachment; filename="seed-tracking.csv"'},
            )
        visible_gardens = {row["tracking_garden_id"] for row in rows}
        selected = next((garden for garden in gardens if str(garden["id"]) == filters["garden"]), None)
        return page(
            "tracking.html", rows=rows, gardens=gardens, steward=steward,
            columns=COLUMNS if steward else MEMBER_COLUMNS, filters=filters,
            sheet_gardens=[selected] if selected else [
                garden for garden in gardens if garden["id"] in visible_gardens and garden["sheet_notes"]
            ],
            selected_garden=selected, print_view=output == "print", error=error,
        ), status

    @app.route("/inventory", methods=["GET", "POST"])
    def intake():
        account = g.account
        if not account:
            return redirect(url_for("login"), 303)
        steward = account["role"] == "steward"
        if request.method == "POST" and not steward:
            abort(403)

        error = None
        status = 200
        if request.method == "POST":
            form = request.form
            try:
                if form.get("action") == "species":
                    create_species(
                        form.get("scientific_name", ""),
                        common_name=form.get("common_name", "").strip() or None,
                    )
                elif form.get("action") == "lot":
                    collected = form.get("collection_date", "").strip()
                    opening = form.get("opening_seeds", "").strip()
                    create_seed_lot(
                        int(form.get("species_id", "")),
                        collection_date=date.fromisoformat(collected) if collected else None,
                        collection_location=form.get("collection_location", "").strip() or None,
                        opening_seeds=int(opening) if opening else None,
                    )
                else:
                    abort(400)
            except ValueError:
                error, status = "Check the name, species, date and opening seed count.", 400
            except errors.UniqueViolation:
                error, status = "That scientific name is already registered.", 409
            except errors.ForeignKeyViolation:
                error, status = "Choose an existing species.", 400
            except Error:
                app.logger.error("Database error while recording intake")
                error, status = "The save could not be confirmed. Check with a steward before retrying.", 503
            else:
                flash("Species registered." if form["action"] == "species" else "Lot registered.")
                return redirect(url_for("intake"), 303)
        try:
            species = list_species()
            lots = list_lots()
        except Error:
            return page(authenticated=True, error="The seed bank catalog is unavailable."), 503
        return page(authenticated=True, steward=steward, species=species, lots=lots, error=error), status

    @app.route("/lots/<int:lot_id>", methods=["GET", "POST"])
    def lot_history(lot_id: int):
        username = session.get("username")
        account = g.account
        if not account:
            return redirect(url_for("login"), 303)
        steward = account["role"] == "steward"
        if request.method == "POST" and not steward:
            abort(403)
        if not 1 <= lot_id <= 2**63 - 1:
            abort(404)
        error = None
        status = 200
        if request.method == "POST":
            form = request.form
            action = form.get("action")
            try:
                if action == "tracking":
                    garden_id = _whole_number(form.get("garden_id", ""), "garden ID", optional=True)
                    if garden_id is not None and not 1 <= garden_id <= 2**63 - 1:
                        abort(404)
                    if not update_lot_tracking(
                        lot_id, garden_id, form.get("reported_ecotype", ""), form.get("tracking_notes", ""),
                    ):
                        abort(404)
                    message = "Tracking details saved."
                elif action == "start_batch":
                    try:
                        started_on = date.fromisoformat(form.get("started_on", ""))
                    except ValueError:
                        raise ValueError("Enter a valid start date.") from None
                    start_batch(
                        lot_id, started_on, _whole_number(form.get("seed_count", ""), "seeds started"),
                        form.get("method", ""), form.get("growing_location", ""), form.get("notes", ""),
                    )
                    message = "Propagation batch started."
                elif action in ("distribution", "planting"):
                    try:
                        distributed_on = date.fromisoformat(form.get("distributed_on", ""))
                        request_id = UUID(form.get("request_id", ""))
                    except ValueError:
                        raise ValueError("Enter a valid date and use a current form.") from None
                    batch_id = _whole_number(form.get("batch_id", ""), "batch ID", optional=True)
                    if batch_id is not None and not 1 <= batch_id <= 2**63 - 1:
                        abort(404)
                    if record_allocation(
                        lot_id, batch_id, _whole_number(form.get("quantity", ""), "distribution count"),
                        distributed_on, request_id, username, recipient=form.get("recipient", ""),
                        destination=form.get("destination", ""), purpose=form.get("purpose", ""),
                        notes=form.get("notes", ""),
                        planting_location=form.get("planting_location", "") if action == "planting" else None,
                    ) is None:
                        abort(404)
                    message = "Planting recorded." if action == "planting" else "Distribution recorded."
                elif action == "observation":
                    try:
                        observed_on = date.fromisoformat(form.get("observed_on", ""))
                        request_id = UUID(form.get("request_id", ""))
                    except ValueError:
                        raise ValueError("Enter a valid observation date and use a current form.") from None
                    planting_id = _whole_number(form.get("planting_id", ""), "planting ID")
                    if not 1 <= planting_id <= 2**63 - 1 or not record_observation(
                        lot_id, planting_id, observed_on,
                        _whole_number(form.get("surviving", ""), "surviving plants", optional=True),
                        _whole_number(form.get("established", ""), "established plants", optional=True),
                        form.get("notes", ""), request_id, username,
                    ):
                        abort(404)
                    message = "Observation recorded."
                elif action == "outcome":
                    batch_id = _whole_number(form.get("batch_id", ""), "batch ID")
                    outcomes = {"": None, "yes": True, "no": False}
                    survival = form.get("survived_to_planting", "")
                    if survival not in outcomes:
                        raise ValueError("Choose a valid survival outcome.")
                    if not 1 <= batch_id <= 2**63 - 1 or not record_outcome(
                        lot_id, batch_id,
                        _whole_number(form.get("produced", ""), "seedlings produced", optional=True),
                        _whole_number(form.get("surviving", ""), "seedlings surviving", optional=True),
                        outcomes[survival], form.get("germination_notes", ""),
                    ):
                        abort(404)
                    message = "Propagation outcome saved."
                elif action in (None, "correction"):
                    record_correction(
                        lot_id, _whole_number(form.get("change", ""), "seed adjustment"),
                        username, form.get("explanation", ""),
                    )
                    message = "Correction recorded."
                else:
                    abort(400)
            except ValueError as exc:
                error, status = str(exc), 400
            except errors.ForeignKeyViolation:
                abort(404)
            except Error:
                app.logger.error("Database error while saving a lot change")
                error, status = "The save could not be confirmed. Check lot history before retrying.", 503
            else:
                flash(message)
                return redirect(url_for("lot_history", lot_id=lot_id), 303)
        try:
            lot = get_lot_history(lot_id, show_correction_details=steward)
            gardens = list_gardens() if steward else []
        except Error:
            return page(authenticated=True, error="Lot history is unavailable."), 503
        if lot is None:
            abort(404)
        return page(authenticated=True, steward=steward, lot=lot, gardens=gardens, error=error,
                    distribution_request_id=uuid4(), planting_request_id=uuid4(),
                    observation_request_id=uuid4()), status

    return app
