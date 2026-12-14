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


HOST = "www.markrainey.me"
MOUNT = "/deowning"
INCLUDES = Path(__file__).resolve().parents[2] / "deployment" / "nginx"


@contextmanager
def isolated_nginx(binary, scratch, upstream):
    scratch.mkdir()
    (scratch / "temp").mkdir()
    (scratch / "logs").mkdir()
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    for source in INCLUDES.glob("*.conf"):
        content = source.read_text(encoding="utf-8").replace("127.0.0.1:5090", f"127.0.0.1:{upstream}")
        (scratch / source.name).write_text(content, encoding="utf-8")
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
                include deowning-nginx-server.conf;
            }}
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
        app = create_app(production_host=HOST, mount=MOUNT)
        upstream = create_server(app, **waitress_settings(HOST, MOUNT, 0))
        worker = Thread(target=upstream.run, daemon=True)
        worker.start()
        try:
            with isolated_nginx(nginx, output / "mounted-nginx", int(upstream.effective_port)) as port:
                check_requests(port, int(upstream.effective_port), passwords, Image, BytesIO)
        finally:
            upstream.close()
            upstream.task_dispatcher.shutdown()
            worker.join(timeout=5)
    print("PASS: Nginx / Waitress / Flask mounted auth, avatars, rate limits and header isolation", flush=True)


def check_requests(port, upstream, passwords, Image, BytesIO):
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

    assert request(MOUNT + "?test=1")[1]["Location"] == f"https://{HOST}{MOUNT}/?test=1"
    assert request("/login", target=upstream, keep_cookie=False)[0] == 400
    direct = request("/login", target=upstream, extra={"Host": HOST}, keep_cookie=False)
    assert direct[0] == 200 and b'action="/deowning/login"' in direct[2] and b"/wrong" not in direct[2]
    status, header, login = request(MOUNT + "/login")
    assert status == 200 and header["X-Deployment-Test"] == "inherited"
    assert header["Cache-Control"] == "no-store" and "Content-Security-Policy" in header
    cookie = cookies["deowning_session"]
    assert cookie["path"] == "/deowning/" and cookie["secure"] and cookie["httponly"] and cookie["samesite"] == "Lax"
    assert not cookie["domain"]
    assert b'action="/deowning/login"' in login
    for path in ("intake.css", "intake.js", "vendor/bootstrap.min.css", "vendor/bootstrap.bundle.min.js"):
        assert f'/deowning/static/{path}'.encode() in login
        assert request(f"{MOUNT}/static/{path}")[0] == 200
    assert request(MOUNT + "/login", {"username": "steward", "password": passwords["steward"]})[0] == 400
    assert request(MOUNT + "/login", {"csrf": csrf(login), "username": "steward",
                                     "password": passwords["steward"]})[1]["Location"] == MOUNT + "/"
    account = request(MOUNT + "/account")[2]
    assert b'data-activity-url="/deowning/account/activity"' in account
    assert request(MOUNT + "/account/activity")[0] == 200
    assert b'href="/deowning/account/profile"' in account
    profile = request(MOUNT + "/account/profile")[2]
    assert request(MOUNT + "/account/profile", {"csrf": csrf(profile), "display_name": "Mounted steward"})[1]["Location"] == MOUNT + "/account/profile"
    assert b"Mounted steward" in request(MOUNT + "/members/steward")[2]
    assert b'action="/deowning/logout"' in account and b'action="/deowning/account/avatar"' in account
    accounts = request(MOUNT + "/accounts")[2]
    invite = request(MOUNT + "/accounts", {"csrf": csrf(accounts), "action": "invite"})[2]
    recover = request(MOUNT + "/accounts", {"csrf": csrf(accounts), "action": "recovery",
                                             "username": "neighbor"})[2]
    assert f'https://{HOST}{MOUNT}/register'.encode() in invite
    assert f'https://{HOST}{MOUNT}/recover'.encode() in recover
    assert b"attacker.invalid" not in invite + recover
    assert request(MOUNT + "/register", keep_cookie=False)[0] == 200
    assert request(MOUNT + "/recover", keep_cookie=False)[0] == 200

    png = BytesIO()
    Image.new("RGB", (16, 16), "green").save(png, format="PNG")
    part = ('--test\r\nContent-Disposition: form-data; name="csrf"\r\n\r\n' + csrf(account)
            + '\r\n--test\r\nContent-Disposition: form-data; name="avatar"; filename="test.png"\r\n'
              'Content-Type: image/png\r\n\r\n').encode()
    avatar = MOUNT + "/account/avatar"
    assert request(avatar, body=part + png.getvalue() + b"\r\n--test--\r\n",
                   content_type="multipart/form-data; boundary=test")[0] == 303
    status, header, result = request(avatar)
    assert status == 200 and header["Content-Type"] == "image/png" and result.startswith(b"\x89PNG")
    assert request(avatar, {"csrf": csrf(account), "action": "remove"})[0] == 303
    assert request(MOUNT + "/logout", {"csrf": csrf(account)})[1]["Location"] == MOUNT + "/login"
    assert request(MOUNT + "/account")[1]["Location"] == MOUNT + "/login"
    registration = request(MOUNT + "/register")[2]
    invite_code = re.search(rb'id="invite-code" value="([^"]+)"', invite)[1].decode()
    password = "mounted-integration-password"
    assert request(MOUNT + "/register", {"csrf": csrf(registration), "invite": invite_code,
                    "username": "mount-check", "password": password, "confirmation": password})[1]["Location"] == MOUNT + "/login"
    recovery = request(MOUNT + "/recover")[2]
    recovery_code = re.search(rb'id="recovery-code" value="([^"]+)"', recover)[1].decode()
    assert request(MOUNT + "/recover", {"csrf": csrf(recovery), "code": recovery_code,
                    "username": "neighbor", "password": password, "confirmation": password})[1]["Location"] == MOUNT + "/login"
    assert any(request(MOUNT + "/login", {})[0] == 429 for _ in range(15))
    assert all(request(MOUNT + "/login")[0] == 200 for _ in range(12))
