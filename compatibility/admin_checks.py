"""Local black-box checks for authenticated Blood admin views and generated CRUD."""

import argparse
import json
import os
import secrets
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path

from compare import BLOOD, request, serve

ADMIN = "/admin/"
LOGIN = ADMIN + "login/"
LOGOUT = ADMIN + "logout/"
QUESTIONS = ADMIN + "polls_question/"
CHOICES = ADMIN + "polls_choice/"
ADD = QUESTIONS + "add/"
CHANGE = QUESTIONS + "9/change/"
DELETE = QUESTIONS + "9/delete/"
POLLS_DETAIL = "/polls/9/"


class Browser:
    """Hold only each test user's own session and CSRF cookie."""

    def __init__(self, port):
        self.port = port
        self.cookie = None
        self.session = None

    def send(self, path, *, fields=None):
        reply = request(self.port, path, fields=fields, cookie=self.cookie, session=self.session)
        if "csrftoken" in reply.cookies:
            self.cookie = reply.cookies["csrftoken"].value
        if "sessionid" in reply.cookies:
            self.session = reply.cookies["sessionid"].value
        return reply

    def login(self, username, password):
        form = self.send(LOGIN)
        if form.status != 200:
            raise RuntimeError(f"Login form unavailable ({form.status})")
        return self.send(
            LOGIN,
            fields={
                "username": username,
                "password": password,
                "csrfmiddlewaretoken": token(form),
            },
        )


def token(reply):
    values = reply.page.controls("hidden", "csrfmiddlewaretoken")
    if not values or not values[0]:
        raise RuntimeError(f"Expected a CSRF form, got status {reply.status}")
    return values[0]


class Checks:
    def __init__(self):
        self.failures = []
        self.results = {}
        self.count = 0

    def check(self, label, actual, expected):
        if label in self.results:
            raise ValueError(f"Duplicate check {label}")
        self.results[label] = actual == expected
        self.count += 1
        if actual != expected:
            self.failures.append(label)
            print(f"FAIL {label}: expected {expected!r}, got {actual!r}")

    def redirect(self, label, reply, path):
        self.check(label, (reply.status, reply.location), (302, path))


def check_admin(cases, port, staff_password, regular_password, viewer_password):
    check, redirect = cases.check, cases.redirect
    guest = Browser(port)
    for label, path in [("admin", ADMIN), ("list", QUESTIONS), ("new", ADD)]:
        redirect(f"guest.{label}", guest.send(path), LOGIN)
    login = guest.send(LOGIN)
    check("guest.login_form", login.status, 200)
    check("guest.login_cookie", bool(guest.cookie), True)
    credentials = {"username": "editor", "password": staff_password}
    check("guest.login_without_csrf", guest.send(LOGIN, fields=credentials).status, 403)
    check("guest.no_session", bool(guest.session), False)
    redirect(
        "guest.cannot_insert",
        guest.send(
            ADD,
            fields={
                "question_text": "unauthorized",
                "pub_date": 0,
                "csrfmiddlewaretoken": token(login),
            },
        ),
        LOGIN,
    )

    regular = Browser(port)
    check("regular.denied", regular.login("reader", regular_password).status, 200)
    check("regular.no_session", bool(regular.session), False)
    redirect("regular.cannot_list", regular.send(QUESTIONS), LOGIN)

    viewer = Browser(port)
    redirect("viewer.login", viewer.login("viewer", viewer_password), ADMIN)
    listing = viewer.send(QUESTIONS)
    check("viewer.can_list", listing.status, 200)
    check("viewer.cannot_list_choices", viewer.send(CHOICES).status, 403)
    check("viewer.hidden_add", ADD in [url for url, _ in listing.page.links], False)
    check("viewer.cannot_add", viewer.send(ADD).status, 403)
    check(
        "viewer.cannot_insert",
        viewer.send(
            ADD,
            fields={
                "question_text": "unauthorized",
                "pub_date": 0,
                "csrfmiddlewaretoken": token(viewer.send(ADMIN)),
            },
        ).status,
        403,
    )

    staff = Browser(port)
    check("staff.incorrect_password", staff.login("editor", "incorrect").status, 200)
    check("staff.no_session_on_failure", bool(staff.session), False)
    success = staff.login("editor", staff_password)
    redirect("staff.login", success, ADMIN)
    check("staff.session_cookie", bool(staff.session), True)
    if not staff.session:
        raise RuntimeError("Successful staff login required for admin CRUD")
    session = success.cookies["sessionid"]
    check(
        "staff.session_attributes",
        (
            session["path"],
            session["samesite"].lower(),
            bool(session["httponly"]),
        ),
        ("/", "lax", True),
    )

    dashboard = staff.send(ADMIN)
    check("staff.dashboard", dashboard.status, 200)
    check("staff.models", QUESTIONS in [url for url, _ in dashboard.page.links], True)
    check("staff.logout_action", ["post", LOGOUT] in dashboard.page.forms, True)
    check("staff.question_list", staff.send(QUESTIONS).status, 200)
    check("staff.unregistered_model", staff.send(ADMIN + "auth_user/").status, 404)
    check("staff.missing_object", staff.send(QUESTIONS + "922/change/").status, 404)
    search = staff.send(QUESTIONS + "?q=Coffee")
    check(
        "staff.search",
        (
            search.status,
            "Coffee &amp; &lt;Tea&gt;?" in search.html,
            "Question 6" in search.html,
        ),
        (200, True, False),
    )
    new_form = staff.send(ADD)
    check("add.form", new_form.status, 200)
    editable = {field.get("name") for field in new_form.page.inputs}
    check(
        "add.model_fields",
        {"question_text", "pub_date"} <= editable and "description" not in editable,
        True,
    )
    new_question = {"question_text": "Added & <New>", "pub_date": 1}
    check("add.csrf_required", staff.send(ADD, fields=new_question).status, 403)
    check("add.rejected_no_write", guest.send(POLLS_DETAIL).status, 404)
    invalid = staff.send(
        ADD,
        fields={
            "question_text": "Invalid & <Record>",
            "pub_date": "not a date",
            "csrfmiddlewaretoken": token(new_form),
        },
    )
    check(
        "add.invalid_form",
        (
            invalid.status,
            'aria-invalid="true"' in invalid.html,
            "Invalid &amp; &lt;Record&gt;" in invalid.html,
        ),
        (200, True, True),
    )
    check("add.invalid_no_write", guest.send(POLLS_DETAIL).status, 404)
    redirect(
        "add.save",
        staff.send(
            ADD,
            fields={
                **new_question,
                "csrfmiddlewaretoken": token(new_form),
            },
        ),
        QUESTIONS,
    )
    added = guest.send(POLLS_DETAIL)
    check("add.visible", (added.status, "Added &amp; &lt;New&gt;" in added.html), (200, True))

    check(
        "viewer.cannot_update",
        viewer.send(
            CHANGE,
            fields={
                "question_text": "unauthorized",
                "pub_date": 0,
                "csrfmiddlewaretoken": token(viewer.send(ADMIN)),
            },
        ).status,
        403,
    )
    check(
        "viewer.cannot_delete",
        viewer.send(
            DELETE,
            fields={
                "csrfmiddlewaretoken": token(viewer.send(ADMIN)),
            },
        ).status,
        403,
    )
    check("viewer.no_write", "Added &amp; &lt;New&gt;" in guest.send(POLLS_DETAIL).html, True)
    redirect("guest.cannot_edit", guest.send(CHANGE), LOGIN)
    edit_form = staff.send(CHANGE)
    check("edit.form", edit_form.status, 200)
    redirect(
        "edit.save",
        staff.send(
            CHANGE,
            fields={
                "question_text": "Edited question",
                "pub_date": 2,
                "csrfmiddlewaretoken": token(edit_form),
            },
        ),
        QUESTIONS,
    )
    edited = guest.send(POLLS_DETAIL)
    check("edit.visible", (edited.status, "Edited question" in edited.html), (200, True))
    choice_form = staff.send(CHOICES + "add/")
    check("choice.form", choice_form.status, 200)
    choice = {
        "question_id": 9,
        "choice_text": "Perhaps",
        "votes": 0,
        "csrfmiddlewaretoken": token(choice_form),
    }
    bad_choice = staff.send(CHOICES + "add/", fields={**choice, "question_id": 200})
    check(
        "choice.foreign_key_error",
        (
            bad_choice.status,
            "errorlist" in bad_choice.html,
            "Perhaps" in staff.send(CHOICES).html,
        ),
        (200, True, False),
    )
    redirect("choice.create", staff.send(CHOICES + "add/", fields=choice), CHOICES)
    check("choice.visible", "Perhaps" in guest.send(POLLS_DETAIL).html, True)
    check("choice.in_list", "Perhaps" in staff.send(CHOICES).html, True)
    check("delete.csrf_required", staff.send(DELETE, fields={}).status, 403)
    check("delete.rejected_no_write", guest.send(POLLS_DETAIL).status, 200)
    confirmation = staff.send(DELETE)
    check("delete.confirmation", confirmation.status, 200)
    redirect(
        "delete.save",
        staff.send(
            DELETE,
            fields={
                "csrfmiddlewaretoken": token(confirmation),
            },
        ),
        QUESTIONS,
    )
    check("delete.removed", guest.send(POLLS_DETAIL).status, 404)
    check("delete.cascade", "Perhaps" in staff.send(CHOICES).html, False)

    check("logout.csrf_required", staff.send(LOGOUT, fields={}).status, 403)
    old_session = staff.session
    redirect(
        "logout.submit",
        staff.send(
            LOGOUT,
            fields={
                "csrfmiddlewaretoken": token(staff.send(ADMIN)),
            },
        ),
        LOGIN,
    )
    check("logout.cookie_cleared", bool(staff.session), False)
    redirect("logout.denied", staff.send(ADMIN), LOGIN)
    redirect("logout.old_session_invalidated", request(port, ADMIN, session=old_session), LOGIN)
    return viewer.session


def check_upgrade(cases, command, db, session, password):
    """Keep the original viewer session, then simulate expiration while stopped."""
    subprocess.run([*command, "upgrade", str(db)], check=True, timeout=60)
    with serve(command, db) as port:
        cases.check("session.persisted", request(port, QUESTIONS, session=session).status, 200)
        staff = Browser(port)
        cases.redirect("upgrade.login", staff.login("editor", password), ADMIN)
        form = staff.send(ADD)
        fields = {field.get("name") for field in form.page.inputs}
        cases.check("upgrade.new_field", "description" in fields, True)
        cases.redirect(
            "upgrade.save",
            staff.send(
                ADD,
                fields={
                    "question_text": "Migrated row",
                    "description": "New column",
                    "pub_date": 3,
                    "csrfmiddlewaretoken": token(form),
                },
            ),
            QUESTIONS,
        )
        cases.check("upgrade.list_value", "New column" in staff.send(QUESTIONS).html, True)

    with closing(sqlite3.connect(db)) as con, con:
        row = con.execute("UPDATE web_session SET expires=1 WHERE session_key=?", (session,))
        cases.check("session.expiry_fixture", row.rowcount, 1)
    with serve(command, db) as port:
        cases.redirect("session.expired", request(port, ADMIN, session=session), LOGIN)
    subprocess.run([*command, "clearsessions", str(db)], check=True, timeout=60)
    with closing(sqlite3.connect(db)) as con:
        cases.check("session.cleanup", con.execute("SELECT COUNT(*) FROM web_session").fetchone()[0], 1)
        cases.check(
            "session.kept_active",
            con.execute(
                "SELECT COUNT(*) FROM web_session WHERE session_key=?",
                (staff.session,),
            ).fetchone()[0],
            1,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blood", type=Path, default=BLOOD)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if not args.blood.is_file():
        parser.error(f"Build the Blood app first. Missing executable {args.blood}")
    command = [str(args.blood.resolve())]
    with tempfile.TemporaryDirectory(prefix="briar-admin-") as work:
        db = Path(work) / "admin.sqlite3"
        for action in ["migrate", "seed"]:
            subprocess.run([*command, action, str(db)], check=True, timeout=60)
        staff_password = secrets.token_urlsafe(24)
        regular_password = secrets.token_urlsafe(24)
        viewer_password = secrets.token_urlsafe(24)
        for action, username, password in [
            ("createsuperuser", "editor", staff_password),
            ("createuser", "reader", regular_password),
            ("createstaff", "viewer", viewer_password),
        ]:
            subprocess.run(
                [*command, action, str(db), username],
                env={**os.environ, "BRIAR_PASSWORD": password},
                check=True,
                timeout=60,
            )
        subprocess.run(
            [*command, "grant", str(db), "viewer", "polls_question.view"],
            check=True,
            timeout=60,
        )
        cases = Checks()
        with serve(command, db) as port:
            session = check_admin(cases, port, staff_password, regular_password, viewer_password)
        check_upgrade(cases, command, db, session, staff_password)
        print(f"{cases.count - len(cases.failures)}/{cases.count} Blood admin checks passed")
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(cases.results, indent=2) + "\n")
        return int(bool(cases.failures))


if __name__ == "__main__":
    sys.exit(main())
