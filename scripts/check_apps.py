"""Black-box checks for local development tooling and a new standalone site."""
from __future__ import annotations

import argparse
import contextlib
import email
import email.policy
import http.client
from http.cookies import SimpleCookie
from pathlib import Path
import re
import socket
import sqlite3
import subprocess
import tempfile
import time
from xml.etree import ElementTree
from urllib.parse import urlencode

FRAMEWORK = Path(__file__).resolve().parents[1] / "framework"
POLLS = FRAMEWORK / "polls"


def command(*args, cwd=FRAMEWORK):
    subprocess.run(args, cwd=cwd, check=True, timeout=600)


@contextlib.contextmanager
def serve(binary, database, *, include_pid=False):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    args = [str(port), str(database)]
    if binary != POLLS:
        args.reverse()
    process = subprocess.Popen([binary, "serve", *args], cwd=database.parent)
    try:
        for _ in range(150):
            if process.poll() is not None:
                raise RuntimeError(f"Server exited with {process.returncode}")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=1):
                    break
            except OSError:
                time.sleep(0.05)
        else:
            raise TimeoutError("Server failed to start")
        yield (port, process.pid) if include_pid else port
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                raise


def send(port, path, status=200, data=None, **headers):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
    try:
        if data is None:
            conn.request("GET", path, headers=headers)
        else:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            conn.request("POST", path, urlencode(data), headers)
        res = conn.getresponse()
        text = res.read().decode()
        assert res.status == status, (path, res.status, text[:160])
        return res.headers, text
    finally:
        conn.close()


def tooling(work):
    migrations = work / "versions"
    def snapshot(*args):
        return subprocess.check_output(
            [POLLS, "makemigrations", migrations, *args], cwd=FRAMEWORK, timeout=30
        )
    plan = snapshot("--dry-run")
    assert b"CREATE TABLE" in plan and not migrations.exists()
    assert snapshot() == plan and (migrations / "0001.json").is_file()
    assert not snapshot()
    generated_db = work / "from-files.db"
    command(POLLS, "applymigrations", generated_db, migrations)
    command(POLLS, "applymigrations", generated_db, migrations, "1")
    with contextlib.closing(sqlite3.connect(generated_db)) as conn:
        assert "description" in [c[1] for c in conn.execute("pragma table_info(polls_question)")]
        assert conn.execute("pragma integrity_check").fetchone()[0] == "ok"

    db = work / "polls.sqlite3"
    for action in ("migrate", "seed", "queue-demo"):
        command(POLLS, action, db)
    command(POLLS, "collectstatic", work / "assets")
    outbox = work / "outbox"
    command(POLLS, "work", db, outbox)
    command(POLLS, "work", db, outbox)
    (filename,) = outbox.glob("*.eml")
    msg = email.message_from_bytes(filename.read_bytes(), policy=email.policy.default)
    assert msg["Subject"] == "Polls"
    assert msg.get_content() == "A local preview of a queued email."
    with contextlib.closing(sqlite3.connect(db)) as conn:
        assert conn.execute("select state, attempt from briar_task").fetchall() == [("done", 1)]
    with serve(POLLS, db) as port:
        headers, css = send(port, "/static/site.css")
        assert css == (work / "assets/site.css").read_text()
        assert headers["ETag"]
        _, empty = send(port, "/static/site.css", 304, **{"If-None-Match": headers["ETag"]})
        assert empty == ""
        headers, body = send(port, "/polls/", **{"Accept-Language": "fr-CA"})
        assert headers["Content-Language"] == "fr"
        assert "Derniers sondages" in body
        headers, body = send(port, "/polls/")
        assert "Latest polls" in body
        assert headers["X-Request-ID"] and "frame-ancestors 'none'" in headers["Content-Security-Policy"]
        for path, tag in (("/sitemap.xml", "urlset"), ("/polls/rss.xml", "rss"), ("/polls/atom.xml", "feed")):
            headers, xml = send(port, path)
            doc = ElementTree.fromstring(xml)
            assert doc.tag.split("}")[-1] == tag and "/polls/7/" in xml and "/polls/8/" not in xml
            send(port, path, 304, **{"If-None-Match": headers["ETag"]})
        send(port, "/polls/", 400, Host="other.invalid")
        send(port, "/polls/18446744073709551615/", 404)
        send(port, "/polls/9/", 404)
        send(port, "/polls/7/")
    # Stop the writer, take a logical backup, and restore into a separate file.
    restored = work / "restored.sqlite3"
    with contextlib.closing(sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)) as source:
        with contextlib.closing(sqlite3.connect(restored)) as target:
            source.backup(target)
            assert target.execute("pragma integrity_check").fetchone()[0] == "ok"
            assert target.execute("pragma foreign_key_check").fetchall() == []
            for table in ("polls_question", "polls_choice", "briar_migrations", "briar_task"):
                query = f"select * from {table} order by 1"
                assert target.execute(query).fetchall() == source.execute(query).fetchall()
    with serve(POLLS, restored) as port:
        assert "Coffee &amp; &lt;Tea&gt;?" in send(port, "/polls/")[1]
        assert "0 votes" in send(port, "/polls/7/results/")[1]
    print("PASS  migrations, middleware, file email, tasks, assets, feeds, language and restore", flush=True)


def project(work):
    root = work / "journal"
    command(POLLS, "startproject", root)
    for notice in ("LICENSE.Unicode", "LICENSE.Django"):
        expected = (FRAMEWORK.parent / "compatibility" / notice).read_bytes()
        assert expected and (root / "vendor/briar" / notice).read_bytes() == expected
    sentinel = root / "app/main.blood"
    content = sentinel.read_bytes()
    result = subprocess.run([POLLS, "startproject", root], cwd=FRAMEWORK, timeout=10)
    assert result.returncode != 0 and sentinel.read_bytes() == content
    # These tests deliberately consume only the public API from the generated package.
    extensions = Path(__file__).with_name("consumer_tests.blood")
    (root / "app/consumer_tests.blood").write_bytes(extensions.read_bytes())
    command("blood", "check", "--frozen", cwd=root)
    command("blood", "test", "--frozen", cwd=root)
    app = root / "notebook"
    command("blood", "build", "--frozen", "--dev", "site.main", "-o", app, cwd=root)
    db = root / "notes.sqlite3"
    command(app, "migrate", db)
    with serve(app, db) as port:
        headers, html = send(port, "/")
        cookies = SimpleCookie(headers["Set-Cookie"])
        cookie = "csrftoken=" + cookies["csrftoken"].value
        csrf = re.search(r'name="csrfmiddlewaretoken" value="(\w+)"', html)[1]
        send(port, "/", 403, {"text": "invalid"})
        headers, _ = send(port, "/", 302, {"text": "<Milk> & tea", "csrfmiddlewaretoken": csrf}, Cookie=cookie)
        assert headers["Location"] == "/"
        assert "&lt;Milk&gt; &amp; tea" in send(port, "/")[1]
        archive = send(port, "/archive/?page=last")[1]
        assert 'href="/notes/1/"' in archive and "Page 1 of 1" in archive
        assert "&lt;Milk&gt; &amp; tea" in send(port, "/notes/1/")[1]
        send(port, "/notes/999/", 404)
        send(port, "/archive/?page=2", 404)
    for action in ("rollback", "migrate"):
        command(app, action, db)
        with contextlib.closing(sqlite3.connect(db)) as conn:
            assert conn.execute("select text from notes").fetchall() == [("<Milk> & tea",)]
            assert ("pinned" in [c[1] for c in conn.execute("pragma table_info(notes)")]) == (action == "migrate")
    # Check opt-in Unix permissions separately, after testing the default package.
    manifest = root / "app/package.blood"
    package = manifest.read_text()
    assert package.count("Package {") == 1 and "ffi: Ffi" not in package
    manifest.write_text(package.replace("Package {", "Package {\n    ffi: Ffi {}"))
    optional = ["consumer_upload_tests.blood", "consumer_admin_site_tests.blood"]
    for name in optional:
        (root / "app" / name).write_bytes(extensions.with_name(name).read_bytes())
    command("blood", "test", "--frozen", "--engine", "native", *("app/" + name for name in optional), cwd=root)
    print("PASS  generated workspace, native build, note submission, rollback and upgrade", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with Python assertions enabled")
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-project", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-check-") as directory:
        tooling(Path(directory))
        if not args.skip_project:
            project(Path(directory))
