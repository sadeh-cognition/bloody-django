"""Loopback HTTP exercise for the generated library site, with an explicit restart."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection
from http.cookies import SimpleCookie
import os
import re
import socket
import subprocess
import time
from urllib.parse import urlencode


def require(ok, message):
    if not ok:
        raise ValueError(message)


@contextmanager
def serve(binary, env, workers):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = subprocess.Popen([binary, "serve", str(port), str(workers)], env=env)
    try:
        for _ in range(250):
            require(process.poll() is None, "Application exited on startup")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=1):
                    break
            except OSError:
                time.sleep(0.04)
        else:
            raise TimeoutError("Server failed to start")
        yield port
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                raise
        require(process.returncode == 0, f"Application exited with {process.returncode}")


class Session:
    def __init__(self, port, host):
        self.port = port
        self.host = host
        self.jar = SimpleCookie()

    def request(self, path, fields=None, file=None):
        headers = {"Host": self.host, "Connection": "close"}
        if self.jar:
            headers["Cookie"] = self.jar.output(header="", sep=";").strip()
        body = None
        if fields is not None:
            headers["Origin"] = "http://" + self.host
            if file is None:
                body = urlencode(fields).encode()
                headers["Content-Type"] = "application/x-www-form-urlencoded"
            else:
                boundary = "briar-library-boundary"
                headers["Content-Type"] = "multipart/form-data; boundary=" + boundary
                items = [f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n'
                         f'{value}\r\n' for key, value in fields.items()]
                items.append(f'--{boundary}\r\nContent-Disposition: form-data; name="attachment"; '
                             'filename="notes.txt"\r\nContent-Type: text/plain\r\n\r\n')
                body = "".join(items).encode() + file + f"\r\n--{boundary}--\r\n".encode()
        connection = HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            connection.request("GET" if fields is None else "POST", path, body, headers)
            reply = connection.getresponse()
            for cookie in reply.headers.get_all("Set-Cookie", []):
                self.jar.load(cookie)
            return reply.status, reply.read().decode(), reply.getheader("Location")
        finally:
            connection.close()

    def login(self, username):
        code, form, _ = self.request("/login/")
        require(code == 200, f"Login form returned {code}")
        code, _, _ = self.request("/login/", {
            "username": username, "password": f"sample {username} credential",
            "csrfmiddlewaretoken": token(form),
        })
        require(code == 302 and "sessionid" in self.jar, f"Login failed with {code}")


def token(html):
    match = re.search(r'name="csrfmiddlewaretoken" value="(\w+)"', html)
    require(match, "Missing CSRF input")
    return match[1]


def exercise(binary, directory, workers, host, title, expected):
    env = dict(os.environ, BRIAR_LIBRARY_RUN=str(directory))
    subprocess.run([binary, "seed"], env=env, check=True, timeout=60)
    change = f'/staff/auth/user/{(directory / "member.txt").read_text()}/change/'
    url = "/fr/upload/"
    with serve(binary, env, workers) as port:
        reader = Session(port, host)
        staff = Session(port, host)
        statuses = [reader.request(url)[0]]
        reader.login("reader")
        code, page, _ = reader.request(url)
        statuses.append(code)
        require("<label>Ajouter un livre</label>" in page, "Missing localized upload form")
        statuses.append(reader.request(url, {"title": title})[0])
        code, _, location = reader.request(url, {"title": title, "csrfmiddlewaretoken": token(page)},
                                           (directory / "attachment.txt").read_bytes())
        statuses.append(code)
        require(location == "/catalog/", f"Unexpected upload response {code}")
        statuses.append(reader.request(change)[0])
        staff.login("curator")
        code, page, _ = staff.request(change)
        statuses.append(code)
        changes = {"username": "archivist", "is_active": "on", "_save": "1",
                   "last_login_0": "2025-03-10", "last_login_1": "13:20:10",
                   "date_joined_0": "2024-01-03", "date_joined_1": "10:30:00",
                   "csrfmiddlewaretoken": token(page)}
        statuses.append(staff.request(change, changes)[0])
        require(statuses == expected["statuses"], f"Unexpected HTTP responses {statuses}")
    (directory / "status.txt").write_text(",".join(map(str, statuses)))
    subprocess.run([binary, "rollback"], env=env, check=True, timeout=60)
    with serve(binary, env, workers) as port:
        def read(_):
            code, page, _ = Session(port, host).request("/catalog/")
            require(code == 200 and page == expected["html"], f"Catalog after restart {code} {page!r}")
            return page

        with ThreadPoolExecutor(max_workers=4) as threads:
            pages = list(threads.map(read, range(16)))
        (directory / "catalog.html").write_text(pages[0])
