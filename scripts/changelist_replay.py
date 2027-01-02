"""Replay the Selenium changelist baseline with pinned Linux x64 browser archives.

Run from compatibility/ with
  uv run --locked --with selenium==4.55.0 --with Pillow==13.0.0 --with tzdata==2026.6 python ../scripts/changelist_replay.py
The testing environment is confined to a temporary directory. The caller
can also use environment() for the corresponding native browser suite.
"""

import argparse
import csv
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.request
import zipfile


ROOT = Path(__file__).resolve().parents[1]
COMPAT = ROOT / "compatibility"
BASELINE = COMPAT / "audits" / "selenium-42e6c3b.csv"
SCOPE = "admin_changelist.tests.SeleniumTests."
EXTRA_METHODS = frozenset({
    "admin_inlines.tests.SeleniumTests.test_add_inline_link_absent_for_view_only_parent_model",
    "admin_inlines.tests.SeleniumTests.test_add_inlines",
    "admin_inlines.tests.SeleniumTests.test_add_stackeds",
    "admin_inlines.tests.SeleniumTests.test_added_stacked_inline_with_collapsed_fields",
    "admin_inlines.tests.SeleniumTests.test_collapsed_inlines",
    "admin_inlines.tests.SeleniumTests.test_delete_inlines",
    "admin_inlines.tests.SeleniumTests.test_delete_invalid_stacked_inlines",
    "admin_inlines.tests.SeleniumTests.test_delete_invalid_tabular_inlines",
    "admin_inlines.tests.SeleniumTests.test_delete_stackeds",
    "admin_inlines.tests.SeleniumTests.test_inline_formset_error",
    "admin_inlines.tests.SeleniumTests.test_inline_formset_error_input_border",
    "admin_inlines.tests.SeleniumTests.test_inlines_verbose_name",
    "admin_inlines.tests.SeleniumTests.test_tabular_inline_delete_layout",
    "admin_inlines.tests.SeleniumTests.test_tabular_inline_layout",
    "admin_inlines.tests.SeleniumTests.test_tabular_inline_with_filter_horizontal",
    "admin_views.test_autocomplete_view.SeleniumTests.test_inline_add_another_widgets",
    "admin_views.test_autocomplete_view.SeleniumTests.test_select",
    "admin_views.test_autocomplete_view.SeleniumTests.test_select_multiple",
    "admin_views.test_related_object_lookups.SeleniumTests.test_related_object_add_js_actions",
    "admin_views.test_related_object_lookups.SeleniumTests.test_related_object_update_with_camel_casing",
    "admin_views.tests.SeleniumTests.test_inline_uuid_pk_add_with_popup",
    "admin_views.tests.SeleniumTests.test_inline_uuid_pk_delete_with_popup",
    "admin_views.tests.SeleniumTests.test_inline_uuid_pk_edit_with_popup",
    "admin_views.tests.SeleniumTests.test_inline_with_popup_cancel_delete",
    "admin_views.tests.SeleniumTests.test_list_editable_popups",
    "admin_views.tests.SeleniumTests.test_list_editable_raw_id_fields",
    "admin_views.tests.SeleniumTests.test_populate_existing_object",
    "admin_views.tests.SeleniumTests.test_prepopulated_fields",
    "admin_views.tests.SeleniumTests.test_related_popup_incorrect_close",
    "admin_views.tests.SeleniumTests.test_related_popup_index",
    "admin_views.tests.SeleniumTests.test_selectbox_height_collapsible_fieldset",
    "admin_views.tests.SeleniumTests.test_selectbox_height_not_collapsible_fieldset",
    "admin_views.tests.SeleniumTests.test_selectbox_selected_rows",
    "admin_views.tests.SeleniumTests.test_updating_related_objects_updates_fk_selects_except_autocompletes",
    "admin_widgets.tests.AdminRawIdWidgetSeleniumTests.test_ForeignKey",
    "admin_widgets.tests.AdminRawIdWidgetSeleniumTests.test_many_to_many",
    "admin_widgets.tests.DateTimePickerSeleniumTests.test_calendar_no_selected_class",
    "admin_widgets.tests.DateTimePickerSeleniumTests.test_calendar_nonday_class",
    "admin_widgets.tests.DateTimePickerSeleniumTests.test_calendar_selected_class",
    "admin_widgets.tests.DateTimePickerSeleniumTests.test_calendar_show_date_from_input",
    "admin_widgets.tests.DateTimePickerSeleniumTests.test_show_hide_date_time_picker_widgets",
    "admin_widgets.tests.DateTimePickerShortcutsSeleniumTests.test_date_time_picker_shortcuts",
    "admin_widgets.tests.HorizontalVerticalFilterSeleniumTests.test_back_button_bug",
    "admin_widgets.tests.HorizontalVerticalFilterSeleniumTests.test_basic",
    "admin_widgets.tests.HorizontalVerticalFilterSeleniumTests.test_filter",
    "admin_widgets.tests.HorizontalVerticalFilterSeleniumTests.test_form_submission_via_enter_key_with_filter_horizontal",
    "admin_widgets.tests.HorizontalVerticalFilterSeleniumTests.test_refresh_page",
    "admin_widgets.tests.ImageFieldWidgetsSeleniumTests.test_clearablefileinput_widget",
    "admin_widgets.tests.ImageFieldWidgetsSeleniumTests.test_clearablefileinput_widget_invalid_file",
    "admin_widgets.tests.ImageFieldWidgetsSeleniumTests.test_clearablefileinput_widget_preserve_clear_checkbox",
    "admin_widgets.tests.RelatedFieldWidgetSeleniumTests.test_ForeignKey_using_to_field",
    "admin_views.test_history_view.SeleniumTests.test_pagination",
    "admin_views.test_password_form.SeleniumAuthTests.test_add_new_user",
    "admin_views.test_password_form.SeleniumAuthTests.test_change_password_for_existing_user",
    "admin_views.test_related_object_lookups.SeleniumTests.test_related_object_link_images_attributes",
    "admin_views.test_related_object_lookups.SeleniumTests.test_related_object_lookup_link_enabled",
    "admin_views.test_related_object_lookups.SeleniumTests.test_related_object_lookup_link_initial_state",
    "admin_views.test_nav_sidebar.SeleniumTests.test_sidebar_can_be_closed",
    "admin_views.test_nav_sidebar.SeleniumTests.test_sidebar_filter_persists",
    "admin_views.test_nav_sidebar.SeleniumTests.test_sidebar_starts_open",
    "admin_views.test_nav_sidebar.SeleniumTests.test_sidebar_state_persists",
    "admin_views.test_skip_link_to_content.SeleniumTests.test_dont_use_skip_link_to_content",
    "admin_views.test_skip_link_to_content.SeleniumTests.test_skip_link_with_RTL_language_doesnt_create_horizontal_scrolling",
    "admin_views.test_skip_link_to_content.SeleniumTests.test_use_skip_link_to_content",
    "admin_views.tests.SeleniumTests.test_cancel_delete_confirmation",
    "admin_views.tests.SeleniumTests.test_cancel_delete_related_confirmation",
    "admin_views.tests.SeleniumTests.test_collapsible_fieldset",
    "admin_views.tests.SeleniumTests.test_first_field_focus",
    "admin_views.tests.SeleniumTests.test_hidden_fields_small_window",
    "admin_views.tests.SeleniumTests.test_input_element_font",
    "admin_views.tests.SeleniumTests.test_login_button_centered",
    "admin_views.tests.SeleniumTests.test_redirect_on_add_view_add_another_button",
    "admin_views.tests.SeleniumTests.test_redirect_on_add_view_continue_button",
    "admin_views.tests.SeleniumTests.test_search_input_filtered_page",
    "forms_tests.field_tests.test_floatfield.FloatFieldHTMLTest.test_float_field_rendering_passes_client_side_validation",
    "forms_tests.tests.test_widgets.LiveWidgetTests.test_textarea_trailing_newlines",
    "view_tests.tests.test_i18n.I18nSeleniumTests.test_javascript_gettext",
    "view_tests.tests.test_i18n.I18nSeleniumTests.test_multiple_catalogs",
})
SELENIUM = "4.55.0"
BROWSER = "153.0.8010.12"
BASE = f"https://storage.googleapis.com/chrome-for-testing-public/{BROWSER}/linux64/"
# Matched Chrome for Testing Linux x64 build and headless WebDriver.
# https://googlechromelabs.github.io/chrome-for-testing/153.0.8010.12.json
ZIP_FILES = {
    "chrome-headless-shell-linux64.zip": (119809080, "a9da028861a0cf789ff25c2fed45f5f1aaf969ed9247835b6a7821a4f7af9d1d"),
    "chromedriver-linux64.zip": (11760885, "b7d5f7c120f7827f3538b416e08b82418eb702f18b680c183f0411c8d7f2df69"),
}


def _download(url, target, size):
    with urllib.request.urlopen(url, timeout=90) as response, target.open("xb") as out:
        remaining = size + 1
        while remaining:
            chunk = response.read(min(1024 * 1024, remaining))
            if not chunk:
                break
            out.write(chunk)
            remaining -= len(chunk)
        if remaining != 1:
            raise ValueError(f"Unexpected download size for {target.name}")


def _verify(stream, size, digest):
    if (os.fstat(stream.fileno()).st_size != size
            or hashlib.file_digest(stream, "sha256").hexdigest() != digest):
        raise ValueError(f"Unexpected size or checksum for {Path(stream.name).name}")
    stream.seek(0)


def environment(work, zip_dir=None):
    """Provide an isolated Chrome for Testing installation and native test environment."""
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise RuntimeError("The pinned browser target requires Linux x86_64")
    if version("tzdata") != "2026.6":
        raise ValueError("The live timezone controls require tzdata 2026.6")
    if version("Pillow") != "13.0.0":
        raise ValueError("The live image controls require Pillow 13.0.0")
    if version("selenium") != SELENIUM:
        raise ValueError(f"Use selenium=={SELENIUM}")
    work = Path(work).resolve()
    work.mkdir(parents=True, exist_ok=False)
    for name, (size, digest) in ZIP_FILES.items():
        path = (Path(zip_dir) if zip_dir else work) / name
        if not zip_dir:
            _download(BASE + name, path, size)
        with path.open("rb") as stream:
            _verify(stream, size, digest)
            with zipfile.ZipFile(stream) as zf:
                zf.extractall(work)
    shell = work / "chrome-headless-shell-linux64" / "chrome-headless-shell"
    driver = work / "chromedriver-linux64" / "chromedriver"
    for binary in (shell, driver):
        binary.chmod(0o700)
    # The unmodified Django tests use the driver's default executable search.
    # Place both discovery names beside the exact driver to avoid system Chrome.
    for name in ("google-chrome", "chrome"):
        (driver.parent / name).symlink_to(shell)
    env = {
        **os.environ,
        "PATH": os.pathsep.join((str(driver.parent), os.environ.get("PATH", ""))),
        "SE_BROWSER_PATH": str(shell),
        "SE_CHROMEDRIVER": str(driver),
        "SE_OFFLINE": "true",
        "SE_AVOID_STATS": "true",
        "NO_PROXY": "localhost,127.0.0.1,::1",
        "no_proxy": "localhost,127.0.0.1,::1",
        "BRIAR_SELENIUM_PYTHON": sys.executable,
    }
    for binary in (shell, driver):
        output = subprocess.check_output([binary, "--version"], env=env, text=True, timeout=20)
        if BROWSER not in output.split():
            raise ValueError(f"Unexpected browser component {output!r}")
    return env


def in_scope(label):
    return label.startswith(SCOPE) or label in EXTRA_METHODS


def names():
    with BASELINE.open(encoding="utf-8", newline="") as stream:
        rows = [r for r in csv.DictReader(stream) if in_scope(r["defining_method"])]
    labels = sorted({row["defining_method"] for row in rows})
    confirm(labels, rows, [])
    return labels


def cases(labels):
    entries = [(name, name) for name in labels]
    base = "admin_widgets.tests.DateTimePickerShortcutsSeleniumTests.test_date_time_picker_shortcuts"
    if base in labels:
        entries.append((base.replace("PickerShortcuts", "PickerAltTimezone"), base))
    return sorted(entries)


def confirm(labels, results, reasons):
    expected = [(case, name, "passed") for case, name in cases(labels)]
    observed = sorted((r["runtime_name"], r["defining_method"], r["python"]) for r in results)
    if (len(set(labels)) != 10 + len(EXTRA_METHODS) or len(labels) != len(set(labels))
            or not EXTRA_METHODS.issubset(labels) or not all(map(in_scope, labels))
            or observed != expected or reasons):
        raise ValueError(f"Missing, duplicate, skipped or unexpected changelist cases: {observed!r}")


def run(archive, work, labels, env):
    """Verify the sdist and replay original Django cases. Return results and skip reasons."""
    import tzdata

    if sorted(labels) != names():
        raise ValueError("Changelist method labels differ from the audited Selenium baseline")
    lock = tomllib.loads((COMPAT / "uv.lock").read_text(encoding="utf-8"))
    package = next(item for item in lock["package"] if item["name"] == "django")
    if version("Django") != package["version"]:
        raise ValueError("Installed Django differs from uv.lock")
    sdist = package["sdist"]
    work = Path(work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    if any(work.iterdir()):
        raise ValueError("Use an empty private Django replay directory")
    if archive is None:
        archive = work / "django.tar.gz"
        _download(sdist["url"], archive, sdist["size"])
    with Path(archive).open("rb") as stream:
        _verify(stream, sdist["size"], sdist["hash"].removeprefix("sha256:"))
        with tarfile.open(fileobj=stream, mode="r:gz") as source:
            source.extractall(work, filter="data")
    root = work / f'django-{package["version"]}'
    data = work / "results.csv"
    details = work / "reasons.json"
    home = work / "home"
    tmp = work / "tmp"
    home.mkdir()
    tmp.mkdir()
    child = {
        **env,
        # Django changes TZ while running the shortcut tests. glibc's
        # tzset() and Python's ZoneInfo must resolve the same legacy aliases.
        "TZDIR": str(Path(tzdata.__file__).parent / "zoneinfo"),
        "TZ": "America/Chicago",
        "BRIAR_RUNTIME_CSV": str(data),
        "BRIAR_REASONS": str(details),
        "PYTHONPATH": os.pathsep.join(map(str, (ROOT / "scripts", COMPAT, root))),
        "HOME": str(home),
        "TMPDIR": str(tmp),
        "XDG_CACHE_HOME": str(home / "cache"),
        "XDG_CONFIG_HOME": str(home / "config"),
        "XDG_DATA_HOME": str(home / "data"),
    }
    subprocess.run([sys.executable, "-B", "runtests.py", "--parallel", "1",
                    "--settings", "browser_settings", "--selenium=chrome", "--headless", *(case for case, _ in cases(labels))],
                   cwd=root / "tests", env=child, check=True, timeout=720)
    with data.open(encoding="utf-8", newline="") as stream:
        results = list(csv.DictReader(stream))
    reasons = json.loads(details.read_bytes())
    confirm(labels, results, reasons)
    return results, reasons


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Local copy of the exact locked Django sdist")
    parser.add_argument("--zip-dir", type=Path, help="Local directory containing both pinned browser ZIPs")
    parser.add_argument("--reports", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="changelist-replay-") as directory:
        root = Path(directory)
        env = environment(root / "browser", args.zip_dir)
        reference = root / "reference"
        entries, _ = run(args.archive, reference, names(), env)
        if args.reports:
            args.reports.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(reference / "results.csv", args.reports / "django.csv")
            shutil.copyfile(reference / "reasons.json", args.reports / "reasons.json")
        print(f"Passed {len(entries)} original Django tests with Selenium {SELENIUM} and Chrome {BROWSER}.")


if __name__ == "__main__":
    main()
