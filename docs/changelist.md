# Optional interactive administration list

Load `changelist.blood` and `changelist_assets.blood` alongside framework sources. They require the framework's existing HTTP transport, SQLite queries, admin registry, permission and session support. No browser process, browser packages, Python code, or separate server is needed to serve the application.

Configure model metadata at startup. Register the displayed fields with `AdminSite.register`. Set `list_display_links: .None` if the first column is editable. Enable bulk operations on the site to use the action toolbar. For example, after registering a model with `list_filter: ["published"]` and a boolean `published` field, use the following list.

```blood
let view = InteractiveList {
    model: article.clone(),
    filters: [InteractiveFilter.boolean("published","Publication status")],
    actions_on_bottom: true,
}
```

Serve `InteractiveList.script()` at `/static/admin/changelist.js` or set `script_url` to another local script mount. Route GET and POST to `view.serve(site,req,mut db)` behind the framework's `Gateway`. Keep the existing authentication portal for login and guard redirects. Use the same origin for forms and scripts. The script runs under `default-src 'self'`. Selection, shift ranges and pending-edit warnings are browser behavior. Server-side action and edit handlers recheck authority and persist changes using the framework admin transactions. Never derive filter declarations or `extra_columns` from URL parameters. Register only scoped display fields and related paths that may safely be rendered. Supply application change links in the normal admin namespace.

This is an optional presentation layer for the existing SQL-backed result grid. It supports text list edits, multiple sort keys including related paths, declarative choices over configured fields, sticky per-view filters in sessionStorage, page selection, and the core action picker. The action limit of 500 records, request limits, database support and model permissions of the underlying admin still apply. The warnings and controls currently use English strings. This overlay does not include full Django administrator styling or JavaScript internationalization.

## Browser verification

Use a private working directory containing production framework `*.blood` files, the unmodified package manifest, lock, native directory and lint policy. Add `changelist/*.blood` and `changelist/selenium_driver.py` to its root. Set the following variables to absolute paths for an installed Selenium Python interpreter and compatible browser and driver.

```sh
export BRIAR_SELENIUM_PYTHON=/path/to/venv/bin/python
export SE_BROWSER_PATH=/path/to/chrome-headless-shell
export SE_CHROMEDRIVER=/path/to/chromedriver
export BLOOD_NO_VERDICT_CACHE=1 BLOOD_TEST_COHORT=1
blood check --frozen changelist*.blood
blood test --frozen --engine native changelist*tests.blood
blood lint --frozen changelist*.blood
```

The reference replay used Django 5.2.20, Selenium 4.55.0, Chrome for Testing headless shell and ChromeDriver 153.0.8010.12. All fixture data is disposable. Each Blood test starts its own real server on a dynamic IPv4 loopback port and creates a test superuser and SQLite store. It drives a new headless browser through the login form and the CSRF middleware, then submits explicit actions and reads the actual browser state. The Python script runs only in the test package. It receives commands, captures observations through Selenium, and returns JSON. It has no application logic, expected values, test-specific branches, or arbitrary script evaluation. Blood compares the ordering against an independent `JoinedQuery.order_by(...).project(...)` on the same database. Extra checks cover save confirmation and audit entries, the 101st result in the bulk confirmation, and actual numeric filtering.

These tests and implementation adapt Django's `tests/admin_changelist` and `django/contrib/admin`. Copyright Django Software Foundation and contributors. See `compatibility/LICENSE.Django`.
