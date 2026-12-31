"""Exercise an isolated Nginx TLS edge, real cookies, request limits and restart.

All listeners and credentials are temporary. No system configuration is changed.
"""
import contextlib
import http.client
import os
import re
import secrets
import shutil
import signal
import socket
import sqlite3
import ssl
import subprocess
import tempfile
import time
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "framework/polls"
IP = "127.0.0.1"


def ports():
    with contextlib.ExitStack() as stack:
        sockets = [stack.enter_context(socket.socket()) for _ in range(3)]
        for sock in sockets:
            sock.bind((IP, 0))
        return [s.getsockname()[1] for s in sockets]


@contextlib.contextmanager
def process(args, cwd, port, **kwargs):
    child = subprocess.Popen(args, cwd=cwd, **kwargs)
    try:
        until = time.monotonic() + 15
        while child.poll() is None and time.monotonic() < until:
            try:
                with socket.create_connection((IP, port), timeout=.5):
                    break
            except OSError:
                time.sleep(.05)
        else:
            raise RuntimeError(f"Child failed to start, exit code {child.poll()}")
        yield child
    finally:
        if child.poll() is None:
            child.send_signal(signal.SIGTERM)
            try:
                assert child.wait(timeout=15) == 0
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
                raise


def check(work):
    nginx = (os.environ.get("NGINX") or shutil.which("nginx") or
             str(Path.home() / ".cache/briar/proxy/usr/sbin/nginx"))
    http_port, tls_port, app_port = ports()
    config = (ROOT / "deploy/nginx.conf.in").read_text()
    for tag, port in zip(("HTTP", "TLS", "APP"), (http_port, tls_port, app_port)):
        config = config.replace(f"@{tag}_PORT@", str(port))
    (work / "nginx.conf").write_text(config)
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
                    "-keyout", "tls.key", "-out", "tls.crt"], cwd=work, check=True, stderr=subprocess.PIPE)
    tls = ssl.create_default_context(cafile=str(work / "tls.crt"))
    args = [nginx, "-p", str(work) + "/", "-c", str(work / "nginx.conf"), "-g", "daemon off;"]
    subprocess.run([*args, "-t"], cwd=work, check=True)
    authority = f"{IP}:{tls_port}"
    origin = f"https://{authority}"
    db = work / "polls.db"
    secret = secrets.token_urlsafe(24)
    for action in ("migrate", "seed"):
        subprocess.run([APP, action, db], cwd=work, check=True)
    subprocess.run([APP, "createsuperuser", db, "localadmin"], cwd=work, check=True,
                   env={**os.environ, "BRIAR_PASSWORD": secret})
    backend = [APP, "serve", str(app_port), db]
    env = {**os.environ, "BRIAR_HTTPS_HOST": authority, "BRIAR_HSTS_SECONDS": "3600", "BRIAR_WORKERS": "3"}
    base = {k: v for k, v in os.environ.items() if not k.startswith("BRIAR_")}
    for config, expected in ((base, {"W004", "W008", "W012", "W016"}), (env, {"W005", "W021"})):
        result = subprocess.run([APP, "check", "--deploy"], check=False, cwd=work, env=config,
                                capture_output=True, text=True, timeout=5)
        assert result.returncode == 1, result
        assert set(re.findall(r"security\.([WE]\d+)", result.stderr)) == expected, result.stderr
    assert subprocess.run([APP, "check", "--deploy"], check=False, cwd=work, env={**base, "BRIAR_HSTS_SECONDS": "3600"},
                          timeout=5, capture_output=True).returncode == 2
    denylist = work / "denylist.txt"
    assert subprocess.run(backend, check=False, cwd=work, env={**env, "BRIAR_PASSWORD_LIST": str(denylist)},
                          timeout=5, capture_output=True).returncode == 2
    denylist.write_text("invalid-listed-value\n")
    for value in ("123456789012345", "invalid-listed-value", "exampleaccount"):
        result = subprocess.run([APP, "createuser", db, "exampleaccount"], check=False, cwd=work, capture_output=True,
                                text=True, timeout=5, env={**base, "BRIAR_PASSWORD": value,
                                                          "BRIAR_PASSWORD_LIST": str(denylist)})
        assert result.returncode == 2 and value not in result.stderr
    for bad in ("", "*.example.com", "user@example.com", "test/path", "example.com:0", "example.com\n"):
        assert subprocess.run(backend, check=False, cwd=work, env={**env, "BRIAR_HTTPS_HOST": bad}, timeout=5).returncode == 2

    def request(path, status=200, data=None, headers=None, cleartext=None, method=None):
        conn = (http.client.HTTPConnection(IP, cleartext, timeout=10) if cleartext else
                http.client.HTTPSConnection(IP, tls_port, timeout=10, context=tls))
        try:
            values = dict(headers or {})
            if data is not None:
                values.setdefault("Content-Type", "application/x-www-form-urlencoded")
            body = urlencode(data) if isinstance(data, dict) else data
            conn.request(method or ("GET" if data is None else "POST"), path, body=body, headers=values)
            reply = conn.getresponse()
            text = reply.read().decode()
            assert reply.status == status, (path, status, reply.status)
            cookies = SimpleCookie()
            for item in reply.headers.get_all("Set-Cookie", []):
                cookies.load(item)
            return text, reply.headers, cookies
        finally:
            conn.close()

    def csrf(html):
        return re.search(r'name="csrfmiddlewaretoken" value="(\w+)"', html)[1]

    with process(args, work, tls_port, stderr=subprocess.PIPE):
        with process(backend, work, app_port, env=env) as server:
            _, headers, _ = request("/polls/?x=a", 308, cleartext=http_port, headers={"Host": "invalid.example"})
            assert headers["Location"] == origin + "/polls/?x=a"
            request("/polls/", 400, headers={"Host": "invalid.example"})

            def probe(name, expected=200):
                route = f"/health/{name}/"
                for verb in ("GET", "HEAD"):
                    payload, headers, jar = request(route, expected, method=verb)
                    assert not payload and not jar and headers["Cache-Control"] == "no-store"

            for name in ("live", "ready"):
                probe(name)
                request(f"/health/{name}/", 405, data={})
            # Each request closes its own connection. Simulate an absent or
            # mismatched volume using only this disposable server's test database.
            saved = work / "saved.db"
            db.rename(saved)
            try:
                probe("ready", 503)
                assert not db.exists()
                probe("live")
                with contextlib.closing(sqlite3.connect(db)) as wrong:
                    wrong.execute("CREATE TABLE unrelated (id INTEGER PRIMARY KEY)")
                    wrong.commit()
                probe("ready", 503)
                db.unlink()
                shutil.copyfile(saved, db)
                with contextlib.closing(sqlite3.connect(db)) as wrong:
                    wrong.execute("ALTER TABLE polls_choice RENAME COLUMN votes TO broken")
                    wrong.commit()
                probe("ready", 503)
                for drift in (
                    "ALTER TABLE polls_choice ADD COLUMN unknown TEXT",
                    "ALTER TABLE polls_choice DROP COLUMN votes; ALTER TABLE polls_choice ADD COLUMN votes INTEGER NOT NULL DEFAULT 9",
                    "ALTER TABLE polls_choice DROP COLUMN votes; ALTER TABLE polls_choice ADD COLUMN votes TEXT NOT NULL DEFAULT '0'",
                    "ALTER TABLE polls_choice DROP COLUMN votes; ALTER TABLE polls_choice ADD COLUMN votes INTEGER DEFAULT 0",
                    "DROP TABLE polls_choice; CREATE TABLE polls_choice (id INTEGER PRIMARY KEY AUTOINCREMENT, question_id INTEGER NOT NULL, choice_text TEXT NOT NULL, votes INTEGER NOT NULL DEFAULT 0)",
                ):
                    shutil.copyfile(saved, db)
                    with contextlib.closing(sqlite3.connect(db)) as wrong:
                        wrong.executescript(drift)
                    probe("ready", 503)
                    probe("live")
            finally:
                saved.replace(db)
            probe("ready")
            request("/polls/", 400, cleartext=app_port, headers={"Host": "invalid.example"})
            _, headers, _ = request("/missing/", 404)
            assert headers["Strict-Transport-Security"] == "max-age=3600"
            assert headers["X-Content-Type-Options"] == "nosniff"
            assert headers["Cross-Origin-Opener-Policy"] == "same-origin"
            forged = {"X-Forwarded-Host": "invalid.example", "X-Forwarded-Proto": "http"}
            xml = request("/sitemap.xml", headers=forged)[0]
            assert "invalid.example" not in xml and origin + "/polls/" in xml
            page, headers, jar = request("/polls/7/")
            assert jar["csrftoken"]["secure"] and jar["csrftoken"]["samesite"] == "Lax"
            cookie = "csrftoken=" + jar["csrftoken"].value
            fields = {"choice": 13, "csrfmiddlewaretoken": csrf(page)}
            for sent in ({}, {"Origin": "https://invalid.example"}, {"Referer": origin+".example/"}):
                request("/polls/7/vote/", 403, fields, {"Cookie": cookie, **sent})
            for sent in ({"Origin": origin}, {"Referer": origin+"/polls/7/"}):
                request("/polls/7/vote/", 302, fields, {"Cookie": cookie, **sent})
            page, headers, jar = request("/admin/login/")
            auth = {"username": "localadmin", "password": secret, "csrfmiddlewaretoken": csrf(page)}
            _, headers, jar = request("/admin/login/", 302, auth,
                                      {"Cookie": "csrftoken=" + jar["csrftoken"].value, "Origin": origin})
            session = jar["sessionid"]
            assert session["secure"] and session["httponly"] and session["samesite"] == "Lax"
            admin_policy = {"private", "no-store", "no-cache", "max-age=0", "must-revalidate"}
            assert set(headers["Cache-Control"].split(", ")) == admin_policy
            _, admin_headers, _ = request("/admin/", headers={"Cookie": "sessionid=" + session.value})
            assert set(admin_headers["Cache-Control"].split(", ")) == admin_policy
            blocked = 0
            for _ in range(15):
                try:
                    request("/admin/login/")
                except AssertionError as error:
                    if error.args[0][-1] != 429:
                        raise
                    blocked += 1
            assert blocked > 0
            request("/polls/")
            # Terminate only our own idle test backend after acknowledged commits.
            server.kill()
            server.wait(timeout=10)
        request("/polls/", 502)
        with contextlib.closing(sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)) as conn:
            assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
            assert conn.execute("SELECT votes FROM polls_choice WHERE id=13").fetchone() == (2,)
        with process(backend, work, app_port, env=env):
            assert "2 votes" in request("/polls/7/results/")[0]
            request("/admin/", headers={"Cookie": "sessionid=" + session.value})
    print("PASS verified live and ready probes, HTTPS, trusted host, security headers, CSRF, secure cookies, rate limits and restart")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    with tempfile.TemporaryDirectory(prefix="briar-proxy-") as directory:
        check(Path(directory))
