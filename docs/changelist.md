# Interactive lists, navigation and browser forms

The optional `changelist/` overlay adds client-side controls to the SQL-backed [admin result grid](admin-change-review.md). It also includes a model update page and a JavaScript translation catalog. Application handlers run in Blood. Chrome, Selenium and Python are test tools only.

## Add the overlay

Copy `changelist.blood`, `changelist_assets.blood`, `changelist_browser.blood` and `changelist_controls.blood` from `changelist/` alongside the framework’s production sources in the same `briar` package. Keep the existing manifest, lock file and native libraries. Exclude `*_tests.blood` and `selenium_driver.py` from the deployment. Keep the existing `Gateway` and its host, session and CSRF checks.

### Register and serve an interactive list

Configure `AdminSite.register` with the allowed display fields, search fields and filters. Set `list_display_links: .None` when the first column is editable. Enable site actions for the action toolbar. For example, if `article` has a Boolean `published` field registered in `list_filter`, the list can offer a status filter and a second action toolbar.

```blood
let view = InteractiveList {
    model: article.clone(),
    filters: [InteractiveFilter.boolean("published", "Publication status")],
    actions_on_bottom: true,
}
```

Mount `InteractiveList.script()` at `/static/admin/changelist.js` or set `script_url` to another local route. Send GET and POST to `view.serve(site, req, mut db)`. Use the existing authentication portal for login and guard redirects. Register matching object change URLs in the normal admin namespace. The external script works with `default-src 'self'`.

The grid supports text edits, sorting on several columns including related paths, declarative filters, shift selection, page selection, selection across pages and pending-edit warnings. Filter panels remember their state in session storage. The server checks authorization on each request. The core admin handles writes, including its 500-record action limit. Configure `filters` and `extra_columns` from trusted application metadata. `InteractiveList.serve` starts with the entire model queryset. For row-level access restrictions, use the lower-level result grid with an authorized queryset and a correspondingly scoped write handler.

### Enable sidebar navigation

Serve `AdminPortal.sidebar_script()` at `/static/admin/js/nav_sidebar.js`. Use `portal.read_with_sidebar(req, mut db)` for the portal’s read routes. For another same-origin script location, pass a local `script_url`. The portal still controls permissions, sidebar visibility and registered models. The sidebar starts expanded. The toggle stores its setting in local storage. The filter uses session storage. Controls remain usable on the current page if browser storage is blocked. The controls use English labels and the overlay supplies no complete admin stylesheet.

### Update an existing model instance

Call `ModelForm.update_page(mut db, req, scope, id, options, template, success_url)` after checking the user’s edit rights. Supply the queryset the user may edit, a trusted form template and a local success path. Include `{% csrf_token %}` and `{{ form.as_p }}` inside a POST form. Declare `FormField { name: "content", kind: .Text, display: .Textarea, strip: false }` when leading and trailing whitespace matters. HTML forms submit textarea line breaks as CRLF. The browser test checks the initial control value and reads the saved value back from SQLite.

### Serve JavaScript translations

Configure `JavaScriptCatalog` with trusted package catalogs and the resolved request locale. Serve `view.browser_script(req)` from a same-origin GET route. It adds `interpolate`, `gettext_noop`, `get_format` and locale formats to the existing gettext runtime. Load the external script before code that uses it. Use DOM text nodes for untrusted strings. The catalog API does not automatically translate the list controls.

### Add user controls, related selectors and history

Mount `AdminPortal.controls_script()` at `/static/admin/js/controls.js`. Call `UserAdminPortal.dispatch_interactive(req, mut db, mut connection)` on user creation and password routes. It keeps the existing superuser checks, password policy, server-side form validation, transaction and log. Disabling password login clears and hides both password fields. For an existing usable credential the form displays a loss warning and switches to the disable button.

Use `portal.related_add(req, mut db)` on model creation GETs. It lists a foreign key’s choices only when the related model grants view access, has an explicit `object_label` and fits the 200-row limit. Use this for models where a viewer can list every row. The underlying integer field remains available otherwise. The script activates the change, view and delete links for a selection. Configure the linked routes and POST handler separately. Related-object popup management is outside this helper’s scope.

On object history routes, `portal.paged_history(req, mut db)` checks the portal’s access rules and renders 100 changes per page, earliest first, ordered by insertion within a timestamp. `?p=2` selects the second page. Dates use UTC.

## Verify the browser behavior

The paired suite covers 24 Django 5.2.20 methods and four independent Blood regressions. Each native test starts a new loopback HTTP server and a disposable Chrome session. Blood owns the models, HTTP handlers, actions and assertions. The test-only Python driver issues a fixed set of browser commands and returns observations. It waits for the old document to be replaced after a submitted form before reporting its destination.

| Django tests | Methods | Browser checks |
| --- | ---: | --- |
| `admin_changelist` | 10 | Selection, pending-edit prompts, filters, ordering and history |
| `admin_views.test_nav_sidebar` | 4 | Opening, accessibility state, persistence and filtering |
| `admin_views.test_history_view` | 1 | Pagination over 1,100 journal entries |
| `admin_views.test_password_form` | 2 | Password controls for new and existing accounts |
| `admin_views.test_related_object_lookups` | 3 | Related icon attributes and selection-dependent links |
| `forms_tests` | 2 | Decimal input validity and a textarea POST round trip |
| `view_tests.tests.test_i18n` | 2 | German contextual plurals, format types and two French catalogs |

The independent checks exercise saving and auditing an edit, selecting a row beyond the first hundred applying a numeric filter and submitting password-disabled accounts through the actual forms.

Use a non-root Linux x86-64 environment with Chromium’s runtime libraries, a working browser sandbox, the project’s Blood toolchain and `uv`. From the repository root, run the paired verifier.

```sh
cd compatibility
uv run --locked --with selenium==4.55.0 python changelist_ports.py --reports ../browser-results
```

The verifier downloads and checks the locked Django source archive and the matching Chrome for Testing headless shell and ChromeDriver 153.0.8010.12. It runs the original methods, stages a private package with framework production files, checks and lints the package, and runs its native tests in release and ASan modes. It writes the browser evidence to the requested directory and refreshes the compatibility report. For a cached run supply `--archive django.tar.gz --zip-dir cft`. The ZIP directory must contain `chrome-headless-shell-linux64.zip` and `chromedriver-linux64.zip`. Cached files undergo the same size and SHA-256 checks.

To check the embedded resources independently, run this optional standard-library command from the repository root.

```sh
python3 scripts/check_browser_fixtures.py
```

Pass `--archive django.tar.gz` to work offline. The script checks the archive against `compatibility/uv.lock` and compares the bytes and declared digests of four compiled translation catalogs and three HTML templates. It reads tar members without extracting the archive or running Django.

The implementation and tests adapt Django’s `django/contrib/admin`, `django/views`, `tests/admin_changelist`, `tests/admin_views`, `tests/forms_tests` and `tests/view_tests`. Copyright Django Software Foundation and contributors. See [Django’s license](../compatibility/LICENSE.Django).
