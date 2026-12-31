"""Exercise the local Polls account CLI and HTTP views against an isolated database."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from http.cookies import SimpleCookie
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
from unittest.mock import patch

import check_apps


USER = "Pat & Morgan"
HOME = "/accounts/"
LOGIN = HOME + "login/"
CHANGE = HOME + "password_change/"
LOGOUT = HOME + "logout/"
COMMON = "This password is too common."


def manage(database, command, *args, password=None, error=None):
    env = os.environ.copy()
    if password is not None:
        env["BRIAR_PASSWORD"] = password
    result = subprocess.run(
        [check_apps.POLLS, command, database, *args], env=env, cwd=database.parent,
        capture_output=True, text=True, timeout=30,
    )
    if password:
        assert password not in result.stdout + result.stderr, command
    assert result.returncode == (2 if error else 0), (command, result.returncode, result.stderr)
    if error:
        assert error in result.stderr, (command, result.stderr)


class Browser:
    """Keep localhost cookies across restarts, including copies for revocation checks."""

    def __init__(self, snapshot=None):
        self.jar = {} if snapshot is None else snapshot.jar.copy()

    def request(self, port, path, status=200, data=None, target=None):
        cookies = "; ".join(f"{key}={value}" for key, value in self.jar.items())
        headers, body = check_apps.send(
            port, path, status, data, Cookie=cookies, Origin=f"http://127.0.0.1:{port}",
        )
        if target:
            assert headers["Location"] == target, path
        if path.startswith(HOME) and status in (200, 302):
            assert headers["Cache-Control"] == "private, no-store", path
        for line in headers.get_all("Set-Cookie", []):
            for name, cookie in SimpleCookie(line).items():
                if name == "sessionid":
                    assert cookie["httponly"] and cookie["samesite"].lower() == "lax"
                    assert cookie["path"] == "/" and int(cookie["max-age"]) >= 0
                if cookie["max-age"] == "0":
                    self.jar.pop(name, None)
                else:
                    self.jar[name] = cookie.value
        return body

    def token(self, port, path):
        body = self.request(port, path)
        token = re.search(r'name="csrfmiddlewaretoken" value="(\w+)"', body)
        assert token and self.jar["csrftoken"], path
        return token[1]

    def login(self, port, password, valid=True):
        fields = dict(username=USER, password=password, csrfmiddlewaretoken=self.token(port, LOGIN))
        before = self.jar["csrftoken"]
        if valid:
            self.request(port, LOGIN, 302, fields, HOME)
            assert self.jar["sessionid"] and self.jar["csrftoken"] != before
        else:
            body = self.request(port, LOGIN, data=fields)
            assert "Enter a valid username and password." in body
            assert password not in body and "sessionid" not in self.jar

    def profile(self, port):
        body = self.request(port, HOME)
        assert "Signed in as Pat &amp; Morgan" in body
        assert f'href="{CHANGE}"' in body and f'action="{LOGOUT}"' in body

    def anonymous(self, port):
        for path in (HOME, CHANGE):
            self.request(port, path, 302, target=LOGIN)

    def change(self, port, current, new, error=None, repeat=None):
        fields = dict(old_password=current, new_password1=new, new_password2=repeat or new,
                      csrfmiddlewaretoken=self.token(port, CHANGE))
        before = self.jar.copy()
        if error:
            body = self.request(port, CHANGE, data=fields)
            assert error in body, error
            assert current not in body and new not in body
            assert before["sessionid"] == self.jar["sessionid"]
        else:
            self.request(port, CHANGE, 302, fields, HOME)
            for name in ("sessionid", "csrftoken"):
                assert self.jar[name] and self.jar[name] != before[name], name


def exercise(database, denied):
    first, second, third = (secrets.token_urlsafe(32) for _ in range(3))
    manage(database, "migrate")
    manage(database, "createuser", USER, password=denied, error=COMMON)
    manage(database, "createuser", USER, password=first)
    manage(database, "grant", USER, "polls_question.view")
    member, other = Browser(), Browser()
    binary = check_apps.POLLS
    with check_apps.serve(binary, database) as port:
        member.anonymous(port)
        member.request(port, LOGIN, 403, dict(username=USER, password=first))
        staff_form = "/admin/login/"
        denied_login = member.request(port, staff_form, data={
            "username": USER, "password": first, "csrfmiddlewaretoken": member.token(port, staff_form),
        })
        assert "Enter a valid staff username and password." in denied_login
        assert first not in denied_login and "sessionid" not in member.jar
        member.login(port, first)
        other.login(port, first)
        assert member.jar["sessionid"] != other.jar["sessionid"]
        member.profile(port)
        for path in ("/admin/", "/admin/polls_question/"):
            member.request(port, path, 403)
        member.request(port, CHANGE, 403, dict(old_password=first, new_password1=second,
                                               new_password2=second))
        member.change(port, third, second, "Check your current password.")
        member.change(port, first, second, "The passwords do not match.", repeat=third)
        member.change(port, first, "small", "Use a password of 12 to 4096 bytes.")
        member.change(port, first, "123456789012", "This password is entirely numeric.")
        member.change(port, first, USER, "The password is too similar to the username.")
        other.profile(port)
        old = Browser(member)
        member.change(port, first, second)
        member.profile(port)
        old.anonymous(port)
        other.anonymous(port)
        Browser().login(port, first, valid=False)
        visitor = Browser()
        visitor.login(port, second)
        previous = Browser(visitor)
        visitor.request(port, LOGOUT, 405)
        visitor.request(port, LOGOUT, 403, {})
        visitor.request(port, LOGOUT, 302, dict(csrfmiddlewaretoken=visitor.token(port, HOME)), LOGIN)
        assert "sessionid" not in visitor.jar
        previous.anonymous(port)
        member.profile(port)
    print("PASS member permissions, password rotation, session revocation and logout")

    manage(database, "changepassword", USER, password=denied, error=COMMON)
    with check_apps.serve(binary, database) as port:
        member.profile(port)
        old.anonymous(port)
        previous.anonymous(port)
        manage(database, "deactivate", USER)
        member.anonymous(port)
        Browser().login(port, second, valid=False)
        manage(database, "activate", USER)
        member.anonymous(port)
        member.login(port, second)
        manage(database, "revokesessions", USER)
        member.anonymous(port)
        member.login(port, second)
        manage(database, "changepassword", USER, password=third)
        member.anonymous(port)
        Browser().login(port, second, valid=False)
        member.login(port, third)
    print("PASS restart, account deactivation, explicit revocation and CLI reset")

    for workers in ("0", "2"):
        with patch.dict(os.environ, BRIAR_WORKERS=workers), check_apps.serve(binary, database) as port:
            peer = Browser()
            peer.login(port, third)
            member.change(port, third, denied, COMMON)
            with ThreadPoolExecutor(max_workers=2) as pool:
                reads = [pool.submit(client.profile, port) for client in (member, peer)]
                for read in reads:
                    read.result()
            Browser().login(port, denied, valid=False)
            Browser().login(port, third)
            if workers == "2":
                previous = Browser(member)
                member.change(port, third, secrets.token_urlsafe(32))
                member.profile(port)
                previous.anonymous(port)
                peer.anonymous(port)
        print(f"PASS configured HTTP password denylist and both sessions (workers={workers})")


def main():
    if not __debug__:
        raise SystemExit("Run account checks with Python assertions enabled.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=check_apps.POLLS)
    binary = parser.parse_args().binary.resolve(strict=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("BRIAR_")}
    with tempfile.TemporaryDirectory(prefix="briar-accounts-") as directory:
        root = Path(directory)
        denylist = root / "passwords.txt"
        denied = "Blocked-" + secrets.token_hex(18)
        denylist.write_text(denied.lower() + "\n", encoding="utf-8")
        env["BRIAR_PASSWORD_LIST"] = str(denylist)
        # serve() selects Polls argument order using the binary path.
        with patch.object(check_apps, "POLLS", binary), patch.dict(os.environ, env, clear=True):
            exercise(root / "accounts.db", denied)


if __name__ == "__main__":
    main()
