"""Run real HTTP Polls checks against separate Django and Blood processes."""

import argparse
import hashlib
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from html.parser import HTMLParser
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urlencode

import django

HOME = Path(__file__).resolve().parent
REFERENCE = [sys.executable, str(HOME / "reference.py")]
BLOOD = HOME.parent / "framework" / "polls"
HOST = "127.0.0.1"
POLL = "/polls/7/"
TITLE = "Coffee & <Tea>?"
TARGET = POLL + "results/"
VOTE = POLL + "vote/"


class Page(HTMLParser):
    """Extract only the controls, links and visible text relevant to voting."""

    def __init__(self, source):
        super().__init__()
        self.text = []
        self.inputs = []
        self.links = []
        self.forms = []
        self.items = []
        self._active = {}
        self.feed(source)
        self.close()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag in ("a", "li"):
            self._active[tag] = (values, [])
        if tag in ("input", "select", "textarea"):
            self.inputs.append(values)
        if tag == "form":
            self.forms.append([values.get("method", "get").lower(), values.get("action")])

    def handle_data(self, data):
        self.text.append(data)
        for _, chunks in self._active.values():
            chunks.append(data)

    def handle_endtag(self, tag):
        if tag in self._active:
            attrs, chunks = self._active.pop(tag)
            label = " ".join("".join(chunks).split())
            if tag == "a":
                self.links.append([attrs.get("href"), label])
            if tag == "li":
                self.items.append(label)

    def controls(self, kind, name):
        return [
            field.get("value", "")
            for field in self.inputs
            if field.get("type") == kind and field.get("name") == name
        ]

    def counts(self):
        result = {}
        for item in self.items:
            if match := re.fullmatch(r"(Yes|No)\D+(\d+)\D*", item):
                result[match.group(1)] = int(match.group(2))
        return result


@dataclass
class Reply:
    status: int
    html: str
    location: str | None
    content_type: str
    cookies: SimpleCookie
    protection: dict

    @property
    def page(self):
        return Page(self.html)


def request(port, path, *, fields=None, cookie=None, session=None, extra_headers=None):
    """Keep redirects visible. Never send a backend's token to the other app."""
    connection = HTTPConnection(HOST, port, timeout=15)
    headers = {"Connection": "close", **(extra_headers or {})}
    cookies = []
    if cookie:
        cookies.append(f"csrftoken={cookie}")
    if session:
        cookies.append(f"sessionid={session}")
    if cookies:
        headers["Cookie"] = "; ".join(cookies)
    body = None
    if fields is not None:
        body = urlencode(fields)
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    try:
        connection.request("POST" if fields is not None else "GET", path, body=body, headers=headers)
        response = connection.getresponse()
        cookies = SimpleCookie()
        for header in response.headers.get_all("Set-Cookie", []):
            cookies.load(header)
        return Reply(
            response.status,
            response.read().decode("utf-8"),
            response.getheader("Location"),
            response.headers.get_content_type(),
            cookies,
            {
                name: response.getheader(name)
                for name in [
                    "X-Content-Type-Options",
                    "X-Frame-Options",
                    "Referrer-Policy",
                    "Cross-Origin-Opener-Policy",
                ]
            },
        )
    finally:
        connection.close()


@contextmanager
def serve(command, db):
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        port = sock.getsockname()[1]
    with subprocess.Popen([*command, "serve", str(port), str(db)]) as process:
        try:
            until = time.monotonic() + 30
            while process.poll() is None:
                try:
                    with socket.create_connection((HOST, port), timeout=0.5):
                        break
                except OSError:
                    if time.monotonic() > until:
                        raise TimeoutError("Server did not start within 30 seconds")
                    time.sleep(0.05)
            else:
                raise RuntimeError(f"Server stopped at startup (exit {process.returncode})")
            yield port
            if process.poll() is not None:
                raise RuntimeError(f"Server stopped unexpectedly (exit {process.returncode})")
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


class Checks:
    def __init__(self):
        self.rows = {}

    def record(self, name, actual, expected):
        if name in self.rows:
            raise ValueError(f"Duplicate check name {name}")
        self.rows[name] = {"observed": actual, "expected": expected, "ok": actual == expected}

    def results(self, port, label, yes, no):
        reply = request(port, TARGET)
        self.record(label, [reply.status, reply.page.counts()], [200, {"Yes": yes, "No": no}])

    def db_rows(self, db, label, yes, no, *, upgraded):
        # Open via SQLite only while the application process is stopped.
        con = sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)
        try:
            self.record(f"{label}.integrity", con.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            self.record(f"{label}.foreign_keys", con.execute("PRAGMA foreign_key_check").fetchall(), [])
            columns = {row[1] for row in con.execute("PRAGMA table_info(polls_question)")}
            self.record(f"{label}.description", "description" in columns, upgraded)
            if upgraded:
                values = None
                if "description" in columns:
                    values = con.execute("SELECT description FROM polls_question ORDER BY id").fetchall()
                self.record(f"{label}.default_applied", values, [("",)] * 8)
            questions = con.execute(
                "SELECT id, question_text, pub_date FROM polls_question ORDER BY id"
            ).fetchall()
            self.record(
                f"{label}.questions",
                questions,
                [
                    (
                        i,
                        TITLE if i == 7 else f"Question {i}",
                        4_102_444_800 if i == 8 else 1_609_459_200 + i * 86_400,
                    )
                    for i in range(1, 9)
                ],
            )
            choices = con.execute(
                "SELECT id, question_id, choice_text, votes FROM polls_choice ORDER BY id"
            ).fetchall()
            self.record(
                f"{label}.choices",
                choices,
                [
                    (i, (i + 1) // 2, "Yes" if i % 2 else "No", {13: yes, 14: no}.get(i, 0))
                    for i in range(1, 17)
                ],
            )
        finally:
            con.close()


def voting_flow(port, checks, concurrency):
    record = checks.record
    index = request(port, "/polls/")
    record("index.response", [index.status, index.content_type], [200, "text/html"])
    record(
        "index.headers",
        index.protection,
        {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "same-origin",
            "Cross-Origin-Opener-Policy": "same-origin",
        },
    )
    links = [link for link in index.page.links if re.fullmatch(r"/polls/[0-9]+/", link[0] or "")]
    record(
        "index.published_order",
        links,
        [[f"/polls/{i}/", TITLE if i == 7 else f"Question {i}"] for i in range(7, 2, -1)],
    )
    record("index.escaped", "Coffee &amp; &lt;Tea&gt;?" in index.html and TITLE not in index.html, True)
    for label, path in [
        ("hidden_detail", "/polls/8/"),
        ("hidden_results", "/polls/8/results/"),
        ("missing", "/polls/12345/"),
        ("bad_id", "/polls/abc/"),
    ]:
        record(f"routing.{label}", request(port, path).status, 404)
    record("routing.older_detail", request(port, "/polls/1/").status, 200)
    redirected = request(port, "/polls?source=example")
    record(
        "routing.append_slash", [redirected.status, redirected.location], [301, "/polls/?source=example"]
    )
    record("routing.vote_method", request(port, VOTE).status, 405)
    detail = request(port, POLL)
    page = detail.page
    record("detail.response", [detail.status, detail.content_type], [200, "text/html"])
    record("detail.title", TITLE in "".join(page.text) and TITLE not in detail.html, True)
    record("detail.form", page.forms, [["post", VOTE]])
    record("detail.choices", page.controls("radio", "choice"), ["13", "14"])
    tokens = page.controls("hidden", "csrfmiddlewaretoken")
    cookie = detail.cookies.get("csrftoken")
    record("csrf.input", len(tokens) == 1 and bool(tokens[0]), True)
    record("csrf.cookie", bool(cookie and cookie.value), True)
    if not tokens or not cookie:
        raise RuntimeError("Cannot exercise voting without a CSRF cookie and form field")
    record(
        "csrf.attributes",
        {
            "path": cookie["path"],
            "same_site": cookie["samesite"].lower(),
            "secure": bool(cookie["secure"]),
            "http_only": bool(cookie["httponly"]),
        },
        {"path": "/", "same_site": "lax", "secure": False, "http_only": False},
    )
    token = ("csrfmiddlewaretoken", tokens[0])
    yes = ("choice", "13")
    no = ("choice", "14")

    checks.results(port, "results.empty", 0, 0)
    record("csrf.no_cookie", request(port, VOTE, fields=[token, yes]).status, 403)
    record("csrf.no_token", request(port, VOTE, fields=[yes], cookie=cookie.value).status, 403)
    record(
        "csrf.bad_token",
        request(
            port,
            VOTE,
            fields=[("csrfmiddlewaretoken", "incorrect"), yes],
            cookie=cookie.value,
        ).status,
        403,
    )
    record(
        "csrf.origin",
        request(
            port,
            VOTE,
            fields=[token, yes],
            cookie=cookie.value,
            extra_headers={"Origin": "https://example.invalid"},
        ).status,
        403,
    )
    record(
        "csrf.header",
        request(
            port,
            VOTE,
            fields=[],
            cookie=cookie.value,
            extra_headers={"X-CSRFToken": tokens[0]},
        ).status,
        200,
    )
    checks.results(port, "csrf.no_writes", 0, 0)

    def vote(*fields):
        return request(port, VOTE, fields=[token, *fields], cookie=cookie.value)

    for label, fields in [
        ("missing", []),
        ("malformed", [("choice", "coffee")]),
        ("unrelated", [("choice", "1")]),
        ("unknown", [("choice", "9000")]),
    ]:
        reply = vote(*fields)
        rendered = reply.page
        record(
            f"invalid.{label}",
            [
                reply.status,
                "You didn't select a choice." in "".join(rendered.text),
                rendered.controls("radio", "choice"),
            ],
            [200, True, ["13", "14"]],
        )
    checks.results(port, "invalid.no_writes", 0, 0)

    reply = vote(yes)
    record("vote.redirect", [reply.status, reply.location], [302, TARGET])
    checks.results(port, "vote.increment", 1, 0)
    reply = vote(yes, no)
    record("vote.multiple_redirect", [reply.status, reply.location], [302, TARGET])
    checks.results(port, "vote.last_value_wins", 1, 1)
    barrier = threading.Barrier(concurrency, timeout=15)

    def simultaneous(_):
        barrier.wait()
        result = vote(yes)
        return [result.status, result.location]

    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        replies = list(executor.map(simultaneous, range(concurrency)))
    record("concurrency.redirects", replies, [[302, TARGET]] * concurrency)
    checks.results(port, "concurrency.no_lost_votes", 1 + concurrency, 1)


def exercise(command, concurrency):
    checks = Checks()
    with tempfile.TemporaryDirectory(prefix="briar-polls-") as work:
        db = Path(work) / "polls.sqlite3"

        def run(action):
            subprocess.run([*command, action, str(db)], check=True, timeout=60)

        run("migrate")
        run("seed")
        checks.db_rows(db, "seed", 0, 0, upgraded=False)
        with serve(command, db) as port:
            voting_flow(port, checks, concurrency)
        checks.db_rows(db, "saved", concurrency + 1, 1, upgraded=False)
        with serve(command, db) as port:
            checks.results(port, "restart.persisted", concurrency + 1, 1)
        run("upgrade")
        checks.db_rows(db, "upgraded", concurrency + 1, 1, upgraded=True)
        with serve(command, db) as port:
            checks.results(port, "upgraded.persisted", concurrency + 1, 1)
        run("rollback")
        checks.db_rows(db, "rolled_back", concurrency + 1, 1, upgraded=False)
        run("upgrade")
        run("upgrade")
        run("migrate")
        checks.db_rows(db, "reapplied", concurrency + 1, 1, upgraded=True)
    return checks.rows


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--self-test", action="store_true", help="Run the harness against two Django instances"
    )
    parser.add_argument("--blood", type=Path, default=BLOOD, help="Polls executable")
    parser.add_argument("--concurrency", type=int, default=8, help="Concurrent votes, from 2 through 32")
    parser.add_argument("--report", type=Path, help="Write normalized observations to JSON")
    args = parser.parse_args()
    if not 2 <= args.concurrency <= 32:
        parser.error("--concurrency must be between 2 and 32")
    if not args.self_test and not args.blood.is_file():
        parser.error(f"Build the Blood app first. Missing executable {args.blood}")
    profile = {}
    if not args.self_test and args.report:
        workers = os.environ.get("BRIAR_WORKERS", "0")
        if not re.fullmatch(r"[0-9]{1,2}", workers) or int(workers) > 32:
            parser.error("BRIAR_WORKERS must be between 0 and 32")
        profile = {"binary_sha256": sha256(args.blood), "workers": int(workers)}
    candidate = REFERENCE if args.self_test else [str(args.blood.resolve())]
    name = "Django control" if args.self_test else "Blood"
    print(f"Django {django.get_version()} vs {name}, {args.concurrency} simultaneous votes", flush=True)
    reference = exercise(REFERENCE, args.concurrency)
    actual = exercise(candidate, args.concurrency)
    if actual.keys() != reference.keys():
        raise RuntimeError("Checks did not cover the same scenarios")
    failures = []
    for case, row in reference.items():
        other = actual[case]
        if not (row["ok"] and other["ok"] and row["observed"] == other["observed"]):
            failures.append(case)
            print(
                f"FAIL {case}: expected {row['expected']!r}, Django {row['observed']!r}, "
                f"{name} {other['observed']!r}"
            )
    total = len(reference)
    print(f"{total - len(failures)}/{total} checks passed")
    if args.report:
        if profile and sha256(args.blood) != profile["binary_sha256"]:
            raise SystemExit("Polls executable changed during the HTTP comparison")
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(
            json.dumps(
                {
                    "django_version": django.get_version(),
                    "candidate": name,
                    **profile,
                    "concurrent_votes": args.concurrency,
                    "failures": failures,
                    "reference": reference,
                    "observations": actual,
                },
                indent=2,
            )
            + "\n"
        )
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
