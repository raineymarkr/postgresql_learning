"""Verify the real proxy includes and production Waitress settings in isolation."""

from contextlib import contextmanager
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from pathlib import Path
import re
import socket
import subprocess
from threading import Thread
import time
from unittest.mock import patch
from urllib.parse import urlencode

from waitress import create_server


LEGACY_HOST = "www.markrainey.me"
ROOT_HOST = "deowning.org"
INCLUDES = Path(__file__).resolve().parents[2] / "deployment" / "nginx"


@contextmanager
def isolated_nginx(binary, scratch, upstream, mount):
    scratch.mkdir()
    (scratch / "temp").mkdir()
    (scratch / "logs").mkdir()
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    for source in INCLUDES.glob("*.conf"):
        content = source.read_text(encoding="utf-8").replace("127.0.0.1:5090", f"127.0.0.1:{upstream}")
        (scratch / source.name).write_text(content, encoding="utf-8")
    server_include = "deowning-nginx-server.conf" if mount else "deowning-nginx-root.conf"
    legacy_server = "" if mount else f"""
        server {{
            listen 127.0.0.1:{port};
            server_name {LEGACY_HOST} markrainey.me;
            include deowning-nginx-redirect.conf;
        }}
    """
    (scratch / "nginx.conf").write_text(f"""
        daemon off;
        pid nginx-test.pid;
        error_log nginx-test-error.log;
        events {{ worker_connections 64; }}
        http {{
            access_log off;
            include deowning-nginx-http.conf;
            server {{
                listen 127.0.0.1:{port};
                add_header X-Deployment-Test inherited always;
                include {server_include};
            }}
            {legacy_server}
        }}
    """, encoding="utf-8")
    args = [str(binary), "-p", scratch.as_posix() + "/", "-c", "nginx.conf", "-e", "stderr"]
    subprocess.run([*args, "-t"], check=True, cwd=scratch, timeout=10)
    process = subprocess.Popen(args, cwd=scratch)
    try:
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError("Isolated Nginx exited before listening")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.05)
        else:
            raise RuntimeError("Isolated Nginx did not listen")
        yield port
    finally:
        if process.poll() is None:
            try:
                subprocess.run([*args, "-s", "quit"], check=True, cwd=scratch, timeout=10)
                process.wait(timeout=10)
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=10)


def check_mounted(nginx, options, output, passwords):
    from PIL import Image
    from io import BytesIO
    from production import waitress_settings
    from web import create_app

    settings = {
        "SEEDBANK_PRODUCTION": "1", "SEEDBANK_SESSION_KEY": "mounted-integration-only-not-a-production-secret",
        "SEEDBANK_LOCAL_HTTP": "1",  # Production cookie stays secure despite an inherited dev flag.
        "DB_HOST": options["host"], "DB_PORT": str(options["port"]), "DB_NAME": options["dbname"],
        "DB_USER": "intake_steward", "DB_PASSWORD": options["password"],
    }
    assert options["dbname"] == "seedbank_test"
    with patch.dict("os.environ", settings):
        for host, mount, mode in ((LEGACY_HOST, "/deowning", "mounted"), (ROOT_HOST, "", "root")):
            app = create_app(production_host=host, mount=mount)
            with app.app_context():
                from flask import url_for

                assert url_for("login") == f"https://{host}{mount}/login"
            upstream = create_server(app, **waitress_settings(host, mount, 0))
            worker = Thread(target=upstream.run, daemon=True)
            worker.start()
            try:
                with isolated_nginx(nginx, output / f"{mode}-nginx", int(upstream.effective_port), mount) as port:
                    check_requests(port, int(upstream.effective_port), passwords, Image, BytesIO, host, mount, mode)
            finally:
                upstream.close()
                upstream.task_dispatcher.shutdown()
                worker.join(timeout=5)
            print(f"PASS: Nginx / Waitress / Flask {mode} auth, avatars, rate limits and header isolation", flush=True)


def check_requests(port, upstream, passwords, Image, BytesIO, host, mount, mode):
    cookies = SimpleCookie()
    spoof = {"Host": "attacker.invalid", "X-Forwarded-Prefix": "/wrong", "X-Forwarded-Host": "attacker.invalid",
             "X-Forwarded-Proto": "http", "X-Forwarded-Port": "81", "Forwarded": "host=attacker.invalid;proto=http"}

    def request(path, data=None, *, body=None, content_type=None, target=port, extra=None, keep_cookie=True):
        headers = dict(spoof)
        if extra:
            headers.update(extra)
        if cookies and keep_cookie:
            headers["Cookie"] = "; ".join(f"{m.key}={m.value}" for m in cookies.values())
        if data is not None:
            body, content_type = urlencode(data), "application/x-www-form-urlencoded"
        if content_type:
            headers["Content-Type"] = content_type
        connection = HTTPConnection("127.0.0.1", target, timeout=5)
        try:
            connection.request("POST" if body is not None else "GET", path, body, headers)
            response = connection.getresponse()
            payload = response.read()
            header = dict(response.getheaders())
            if keep_cookie and "Set-Cookie" in header:
                cookies.load(header["Set-Cookie"])
            return response.status, header, payload
        finally:
            connection.close()

    def csrf(document):
        return re.search(rb'name="csrf" value="([^"]+)"', document)[1].decode()

    if mount:
        assert request(mount + "?test=1")[1]["Location"] == f"https://{host}{mount}/?test=1"
    else:
        for old_host in (LEGACY_HOST, "markrainey.me"):
            legacy = {"Host": old_host}
            for old, new in (
                ("/deowning?test=1", "/?test=1"),
                ("/deowning/", "/"),
                ("/deowning/register?invite=a%2Bb&x=1&x=2", "/register?invite=a%2Bb&x=1&x=2"),
                ("/deowning/recover?code=abc", "/recover?code=abc"),
                ("/deowning/static/a%20b", "/static/a%20b"),
            ):
                status, header, _ = request(old, extra=legacy, keep_cookie=False)
                assert status == 302 and header["Location"] == f"https://{host}{new}"
            assert request("/deowning/login", {}, extra=legacy, keep_cookie=False)[0] == 405
            assert request("/deowning-other", extra=legacy, keep_cookie=False)[0] == 404
    assert request("/login", target=upstream, keep_cookie=False)[0] == 400
    direct = request("/login", target=upstream, extra={"Host": host}, keep_cookie=False)
    assert direct[0] == 200 and f'action="{mount}/login"'.encode() in direct[2] and b"/wrong" not in direct[2]
    status, header, login = request(mount + "/login")
    assert status == 200 and header["X-Deployment-Test"] == "inherited"
    assert header["Cache-Control"] == "no-store" and "Content-Security-Policy" in header
    cookie = cookies["deowning_session"]
    assert cookie["path"] == f"{mount}/" and cookie["secure"] and cookie["httponly"] and cookie["samesite"] == "Lax"
    assert not cookie["domain"]
    assert f'action="{mount}/login"'.encode() in login
    for path in ("intake.css", "intake.js", "vendor/bootstrap.min.css", "vendor/bootstrap.bundle.min.js"):
        assert f'{mount}/static/{path}'.encode() in login
        assert request(f"{mount}/static/{path}")[0] == 200
    assert request(mount + "/login", {"username": "steward", "password": passwords["steward"]})[0] == 400
    assert request(mount + "/login", {"csrf": csrf(login), "username": "steward",
                                     "password": passwords["steward"]})[1]["Location"] == mount + "/"
    account = request(mount + "/account")[2]
    assert f'data-activity-url="{mount}/account/activity"'.encode() in account
    assert request(mount + "/account/activity")[0] == 200
    profile_path = mount + "/account/profile"
    assert f'href="{profile_path}"'.encode() in account
    profile = request(profile_path)[2]
    display_name = f"{mode.capitalize()} steward"
    status, header, _ = request(profile_path, {"csrf": csrf(profile), "display_name": display_name})
    assert status == 303 and header["Location"] == profile_path
    assert display_name.encode() in request(mount + "/members/steward")[2]
    board_path = mount + "/divlab"
    board = request(board_path)[2]
    assert b'name="divlab_topics"' in board
    assert b"Broad service areas" in board
    status, header, _ = request(board_path, {
        "csrf": csrf(board), "action": "post", "title": f"{mode} parent", "description": "Fixture",
    })
    assert status == 303
    parent_id = header["Location"].split("#request-")[1]
    follow_up = request(f"{board_path}?follow_up={parent_id}")[2]
    assert f'action="{board_path}"'.encode() in follow_up
    status, header, _ = request(board_path, {
        "csrf": csrf(follow_up), "action": "post", "parent_request_id": parent_id,
        "title": f"{mode} follow-up", "description": "Fixture",
    })
    assert status == 303 and header["Location"].startswith(board_path + "#request-")
    assert f'href="{board_path}#request-{parent_id}">{mode} parent</a>'.encode() in request(board_path)[2]
    projects_path = mount + "/projects"
    listing = request(projects_path)[2]
    status, header, _ = request(projects_path, {
        "csrf": csrf(listing), "title": f"{mode} project", "description": "Private fixture",
    })
    assert status == 303 and header["Location"].startswith(projects_path + "/")
    assert b"Private fixture" in request(header["Location"])[2]
    assert f'action="{mount}/logout"'.encode() in account and f'action="{mount}/account/avatar"'.encode() in account
    accounts = request(mount + "/accounts")[2]
    invite = request(mount + "/accounts", {"csrf": csrf(accounts), "action": "invite"})[2]
    recover = request(mount + "/accounts", {"csrf": csrf(accounts), "action": "recovery",
                                             "username": "neighbor"})[2]
    assert f'https://{host}{mount}/register'.encode() in invite
    assert f'https://{host}{mount}/recover'.encode() in recover
    assert b"attacker.invalid" not in invite + recover
    assert request(mount + "/register", keep_cookie=False)[0] == 200
    assert request(mount + "/recover", keep_cookie=False)[0] == 200

    png = BytesIO()
    Image.new("RGB", (16, 16), "green").save(png, format="PNG")
    part = ('--test\r\nContent-Disposition: form-data; name="csrf"\r\n\r\n' + csrf(account)
            + '\r\n--test\r\nContent-Disposition: form-data; name="avatar"; filename="test.png"\r\n'
              'Content-Type: image/png\r\n\r\n').encode()
    avatar = mount + "/account/avatar"
    assert request(avatar, body=part + png.getvalue() + b"\r\n--test--\r\n",
                   content_type="multipart/form-data; boundary=test")[0] == 303
    status, header, result = request(avatar)
    assert status == 200 and header["Content-Type"] == "image/png" and result.startswith(b"\x89PNG")
    assert request(avatar, {"csrf": csrf(account), "action": "remove"})[0] == 303
    assert request(mount + "/logout", {"csrf": csrf(account)})[1]["Location"] == mount + "/login"
    assert request(mount + "/account")[1]["Location"] == mount + "/login"
    registration = request(mount + "/register")[2]
    invite_code = re.search(rb'id="invite-code" value="([^"]+)"', invite)[1].decode()
    password = passwords["neighbor"]
    assert request(mount + "/register", {"csrf": csrf(registration), "invite": invite_code,
                    "username": f"{mode}-check", "password": password, "confirmation": password})[1]["Location"] == mount + "/login"
    recovery = request(mount + "/recover")[2]
    recovery_code = re.search(rb'id="recovery-code" value="([^"]+)"', recover)[1].decode()
    assert request(mount + "/recover", {"csrf": csrf(recovery), "code": recovery_code,
                    "username": "neighbor", "password": password, "confirmation": password})[1]["Location"] == mount + "/login"
    for username in (f"{mode}-check", "neighbor"):
        login = request(mount + "/login")[2]
        assert request(mount + "/login", {"csrf": csrf(login), "username": username,
                                         "password": password})[1]["Location"] == mount + "/"
        account = request(mount + "/account")[2]
        assert request(mount + "/logout", {"csrf": csrf(account)})[0] == 303
    assert any(request(mount + "/login", {})[0] == 429 for _ in range(15))
    assert request(mount + "/register", {})[0] == 429
    assert request(mount + "/recover", {})[0] == 429
    assert all(request(mount + "/login")[0] == 200 for _ in range(12))
