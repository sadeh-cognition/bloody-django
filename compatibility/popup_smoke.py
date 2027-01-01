"""Verify the admin popup HTML, script and same-origin opener in Chromium."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
# All requests are intercepted in Playwright. No listening socket is needed.
ORIGIN = "http://127.0.0.1:8101"
SCRIPT = "/static/admin/js/popup_response.js"


def build(work):
    framework = work / "framework"
    framework.mkdir()
    for pattern in ("*.blood", "package.lock", "blood-lint.json", "native/libsodium.so", "native/libbriar_crypto.so"):
        for path in (ROOT / "framework").glob(pattern):
            if path.name.endswith("_tests.blood"):
                continue
            target = framework / path.relative_to(ROOT / "framework")
            target.parent.mkdir(exist_ok=True)
            shutil.copyfile(path, target)
    shutil.copyfile(ROOT / "scripts/popup_probe.blood", framework / "popup_probe.blood")
    program = work / "render"
    subprocess.run(["blood", "pkg", "fetch"], cwd=framework, check=True)
    subprocess.run(["blood", "build", "--frozen", "--dev", "popup.main", "-o", program],
                   check=True, cwd=framework)
    return program


def exercise(browser, program, message):
    result = subprocess.run([program, json.dumps(message, ensure_ascii=False)], capture_output=True,
                            check=True, timeout=30, encoding="utf-8")
    markup, javascript = [json.loads(line) for line in result.stderr.splitlines()]
    requested = []
    errors = []

    def respond(route):
        requested.append(route.request.url)
        if route.request.url == ORIGIN + "/":
            route.fulfill(content_type="text/html; charset=utf-8", body="""<!doctype html>
                <button onclick="window.child=window.open('/popup')">Open</button>
                <script>
                window.received = [];
                window.onmessage = event => {
                    if (event.origin === location.origin && event.source === window.child) {
                        window.received.push(event.data);
                    }
                };
                </script>""")
        elif route.request.url == ORIGIN + "/popup":
            route.fulfill(content_type="text/html; charset=utf-8", body=markup)
        elif route.request.url == ORIGIN + SCRIPT:
            route.fulfill(content_type="text/javascript; charset=utf-8", body=javascript)
        else:
            route.abort()

    context = browser.new_context(service_workers="block")
    try:
        context.set_default_timeout(10000)
        context.route("**/*", respond)
        context.on("weberror", lambda error: errors.append(str(error.error)))
        page = context.new_page()
        page.goto(ORIGIN + "/")
        page.get_by_role("button", name="Open").click()
        page.wait_for_function("() => received.length > 0 && child.closed")
        received = page.evaluate("window.received")
        if received != [{"type": "briar.admin.popup", "data": message}] or errors:
            raise RuntimeError(f"Unexpected popup result {received!r} or errors {errors!r}")
        if requested != [ORIGIN + path for path in ("/", "/popup", SCRIPT)]:
            raise RuntimeError(f"Unexpected popup requests {requested!r}")
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-popup-") as work:
        program = build(Path(work))
        with sync_playwright() as driver:
            browser = driver.chromium.launch(headless=True, executable_path=args.chromium)
            try:
                for payload in [
                    {"value": "1", "obj": 'O\'Brien & "Co" <test> / 東京\\'},
                    {"action": "change", "value": "2", "new_value": "3", "obj": "Café"},
                    {"action": "delete", "value": "4"},
                ]:
                    exercise(browser, program, payload)
            finally:
                browser.close()
    print("PASS  Chromium received three exact admin popup messages and observed closure")


if __name__ == "__main__":
    main()
