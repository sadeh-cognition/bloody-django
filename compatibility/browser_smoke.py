"""Exercise the local Blood application through a fresh headless Chromium profile."""

import argparse
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

from compare import BLOOD, HOST, TITLE, serve


def navigate(page: Page, base: str, password: str):
    page.goto(base + "/polls/")
    page.get_by_role("link", name=TITLE, exact=True).click()
    expect(page).to_have_url(base + "/polls/7/")
    expect(page.get_by_role("heading", name=TITLE, exact=True)).to_be_visible()

    page.get_by_role("button", name="Vote", exact=True).click()
    expect(page.get_by_role("alert")).to_have_text("You didn't select a choice.")
    page.get_by_role("radio", name="Yes", exact=True).check()
    page.get_by_role("button", name="Vote", exact=True).click()
    expect(page).to_have_url(base + "/polls/7/results/")
    expect(page.get_by_role("listitem")).to_have_text(["Yes — 1 vote", "No — 0 votes"])
    print("Polls form showed validation errors and recorded one vote.")

    page.get_by_role("link", name="Administration", exact=True).click()
    expect(page).to_have_url(base + "/admin/login/")
    page.get_by_label("Username").fill("editor")
    page.get_by_label("Password").fill(password)
    page.get_by_role("button", name="Sign in").click()
    expect(page).to_have_url(base + "/admin/")
    page.get_by_role("link", name="polls question", exact=True).click()
    page.get_by_role("link", name="Add record").click()
    title = "Tea & <Coffee>"
    edited = "Tea & <Coffee> — revised"
    page.get_by_label("question text").fill(title)
    page.get_by_label("pub date").fill("1704067200")
    page.get_by_role("button", name="Save").click()
    row = page.get_by_role("row").filter(has_text=title)
    expect(row).to_have_count(1)
    row.get_by_role("link", name="Change").click()
    expect(page.get_by_label("question text")).to_have_value(title)
    page.get_by_label("question text").fill(edited)
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("cell", name=edited, exact=True)).to_be_visible()
    print("Generated admin forms created and edited a question.")

    page.get_by_role("link", name="Briar / Administration", exact=True).click()
    page.get_by_role("button", name="Sign out").click()
    expect(page).to_have_url(base + "/admin/login/")
    page.goto(base + "/admin/polls_question/")
    expect(page).to_have_url(base + "/admin/login/")
    expect(page.get_by_label("Username")).to_be_visible()
    page.get_by_role("link", name="View site").click()
    expect(page.get_by_role("link", name=edited, exact=True)).to_be_visible()
    print("Logout blocked admin access and the edited question appeared on the public page.")


def exercise(port, password, chromium):
    base = f"http://{HOST}:{port}"
    with sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True, executable_path=chromium)
        print(f"Chromium {browser.version} on a disposable profile", flush=True)
        try:
            context = browser.new_context(locale="en-US", service_workers="block")
            context.set_default_timeout(10000)
            context.route(
                "**/*",
                lambda route: (
                    route.continue_() if route.request.url.startswith(base + "/") else route.abort()
                ),
            )
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            navigate(page, base, password)
            if errors:
                raise RuntimeError(f"Uncaught page errors: {errors}")
        finally:
            browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blood", type=Path, default=BLOOD)
    parser.add_argument("--chromium", type=Path, help="Override the Playwright-managed Chromium executable")
    args = parser.parse_args()
    if not args.blood.is_file():
        parser.error(f"Build the Blood app first. Missing executable {args.blood}")
    command = [str(args.blood.resolve())]
    with tempfile.TemporaryDirectory(prefix="briar-browser-") as work:
        db = Path(work) / "browser.sqlite3"
        for action in ["migrate", "seed"]:
            subprocess.run([*command, action, str(db)], check=True, timeout=60)
        password = secrets.token_urlsafe(24)
        subprocess.run(
            [*command, "createsuperuser", str(db), "editor"],
            env={**os.environ, "BRIAR_PASSWORD": password},
            check=True,
            timeout=60,
        )
        with serve(command, db) as port:
            exercise(port, password, args.chromium)
    return 0


if __name__ == "__main__":
    sys.exit(main())
