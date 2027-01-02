# Interactive lists, navigation and browser forms

The optional `changelist/` overlay adds client-side controls to the SQL-backed [admin result grid](admin-change-review.md). It also includes a model update page and a JavaScript translation catalog. Application handlers run in Blood. Chrome, Selenium and Python are test tools only.

## Add the overlay

Copy the production `.blood` files from `changelist/` alongside the framework’s production sources in the same `briar` package. Keep the existing manifest, lock file and native libraries. Exclude `*_tests.blood` and `selenium_driver.py` from the deployment. Keep the existing `Gateway` and its host, session and CSRF checks.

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

### Add keyboard navigation and confirmation pages

Use `AdminNavigation` around the standard `AdminDisplay` handlers. Register the three static GET routes below on the same origin. Mount `navigation.serve(req, mut db)` behind `Gateway` for the portal’s dynamic routes. These helpers expect the built-in layout, submit controls and field markup. Applications with custom templates can use the underlying admin APIs directly.

| Route | Handler |
| --- | --- |
| `/static/admin/navigation.css` | `AdminNavigation.styles()` |
| `/static/admin/navigation.js` | `AdminNavigation.script()` |
| `/static/admin/js/nav_sidebar.js` | `AdminPortal.sidebar_script()` |

```blood
let navigation = AdminNavigation {
    display: admin_display,
    collapse: [("article", "Some fields")],
}
```

The first Tab reveals a link to the main content. Press Enter to bypass the toolbar and sidebar. The add page focuses the first usable control. To start a group collapsed, list its model table and `ModelAdmin.fieldsets` heading as above. Fields with validation errors stay visible. Configure `AdminDisplayModel.split_datetime` for split inputs in standard add forms. Search and add links follow the model’s registered options and the viewer’s permissions. Save actions continue through the existing `AdminDisplayModel.writable` allowlist.

Per-object deletion is disabled by default. To enable it, list the model’s table in `deletable`, mount the corresponding change, delete and list URLs, and register dependencies with the admin. Use this for ordinary integer-key models with model-level authorization. The collector checks permissions and records dependent rows. Confirmation requires a CSRF-protected POST and a matching deletion stamp. Cancel returns to the preceding same-origin change page when it matches the selected object, with a direct change link as fallback. This navigation helper handles same-window deletion. The separate popup editors are described below.

### Connect the optional browser controls

Use the static assets from the pinned Django 5.2.20 distribution. Place the trusted `django/contrib/admin/static/admin` directory at `admin-static/` in the server’s working directory. Keep it separate from uploaded content. Retain the package and vendor license notices. Mount the required GET routes at `/static/admin/` on the application origin. The overlay uses the matching JavaScript, CSS, icons, jQuery and Select2. The Linux package excludes the Django distribution. The test runner stages it from the verified source archive.

* [Inline forms](../changelist/changelist_inlines.blood) use `BrowserInlines.asset` and `BrowserInlines.serve`. Configure allowed fields and foreign keys, register the related tables and grant parent and child permissions. Scalar add screens validate both levels and commit the parent and children together. They support dynamic add, delete, validation, collapse and duplicate recovery. Existing-record layouts, repeated panels and many-to-many selector previews reject submissions.
* [Related fields](../changelist/changelist_relations.blood) combine `AdminSite.autocomplete_view`, `AdminAutocompleteWidget.media` and `stacked_empty_rows`. On POST, validate every selected key against the authorized queryset. The helper renders unbound rows. `AdminActionReview.add_popup` uses the ordinary editor, requires an ID target, and preserves popup state on validation errors. It uses Django’s `popup_response.js` with `RelatedObjectLookups.js`. Keep that pair separate from Briar’s postMessage response script.
* [Popup editors](../changelist/changelist_views.blood) support integer or UUID keys, related selections, nested windows, raw IDs and limited choices. The host must authorize the operation and model before calling `PopupEntity.respond`. Supply trusted local URL prefixes and schema names. Scope this helper to tables of at most 2,000 rows. Authorize related objects separately. Keep the supplied HTML content trusted and escape dynamic values.
* [Prepopulated fields](../changelist/changelist_views_prepopulate.blood) support stacked, fieldset and tabular entry groups with up to 32 initial extra rows. Revalidate submitted rows and wrap parent and child saves in a transaction. The browser preserves manually edited slugs.
* [Interactive widgets](../changelist/changelist_widgets.blood) include raw ID controls, dual lists and split date and time inputs. Configure local time zone data and localized month names. The supplied format script uses ISO dates and 24-hour times. Applications handle authorization, multipart validation and persistence. The upload comparison uses the [image parser](../images/images_parser.blood) and [image fields](../images/images_forms.blood).

The sample sites in the test sources use temporary databases and disposable accounts. Keep them out of deployments.

## Verify the browser behavior

The paired suite covers 88 Django 5.2.20 methods in 89 executions and seven independent Blood regressions. Django exercises the shortcut method under two server time zones. The matching Blood method runs both with a Chicago browser, testing Singapore and New York local times. Each live native case starts its own loopback server and disposable Chrome sessions. Blood owns the models, HTTP handlers, actions and assertions. The test-only Python driver issues a fixed set of browser commands and returns observations. It waits for the old document to be replaced after a submitted form before reporting its destination.

| Django tests | Methods | Browser checks |
| --- | ---: | --- |
| `admin_changelist` | 10 | Selection, pending-edit prompts, filters, ordering and history |
| `admin_views.test_nav_sidebar` | 4 | Opening, accessibility state, persistence and filtering |
| `admin_views.test_history_view` | 1 | Pagination over 1,100 journal entries |
| `admin_views.test_password_form` | 2 | Password controls for new and existing accounts |
| `admin_views.test_related_object_lookups` | 5 | Icons, conditional links and popup updates across related selectors |
| `admin_views.test_autocomplete_view` | 3 | Empty, paginated and filtered dropdowns, multiple selection and dynamic inlines |
| `admin_inlines` | 15 | Stacked and tabular editors, duplicate correction, layout, validation, permissions and saves |
| `admin_widgets` | 17 | Calendars, time zones, popups, file clearing, image errors and dual lists |
| `admin_views.test_skip_link_to_content` | 3 | Tab order, keyboard activation and right-to-left overflow |
| `admin_views.tests` | 24 | Forms, login layout, search, saves, cancellation, UUID popups, related object updates, selectors and slugs |
| `forms_tests` | 2 | Decimal input validity and a textarea POST round trip |
| `view_tests.tests.test_i18n` | 2 | German contextual plurals, format types and two French catalogs |

The independent checks exercise saving and auditing an edit, selecting a row beyond the first hundred, applying a numeric filter, submitting password-disabled accounts and confirming a deletion with related records. The keyboard checks measure real browser focus. The filtered search fixture shows its integer and Boolean columns as read-only values. The test verifies the search control’s width, the active query and the matching database result. The right-to-left check measures `scrollWidth` and `offsetWidth`, correcting a spelling error in the original assertion. Two additional regressions exercise caption escaping in a dynamically created link and refusal of ambiguous popup parameters before writes. These checks cover browser behavior and layout measurements. They do not compare screenshots.

Use a non-root Linux x86-64 environment with Chromium’s runtime libraries, a working browser sandbox, the project’s Blood toolchain and `uv`. From the repository root, run the paired verifier.

```sh
cd compatibility
uv run --locked --with selenium==4.55.0 --with Pillow==13.0.0 --with tzdata==2026.6 python changelist_ports.py --reports ../browser-results
```

The verifier downloads and checks the locked Django source archive and the matching Chrome for Testing headless shell and ChromeDriver 153.0.8010.12. It runs the original methods, stages a private package with framework production files, checks and lints the package, and runs its native tests in release and ASan modes. It writes the browser evidence to the requested directory and refreshes the compatibility report. For a cached run supply `--archive django.tar.gz --zip-dir cft`. The ZIP directory must contain `chrome-headless-shell-linux64.zip` and `chromedriver-linux64.zip`. Cached files undergo the same size and SHA-256 checks.

The initial 37-method reference run passed with unmodified Selenium. Four subsequent stock-driver runs exposed a race in three methods. Django queries SQLite immediately after clicking a submit input. In those runs a textarea still contained its pre-submit value or a newly created section was missing.

The [reference driver](../scripts/browser_settings.py) extends Selenium's Chrome provider in the test subprocess. It observes same-tab POST submissions from submit inputs in the main window. Popup saves can close their own window, so the upstream popup tests control their waits. After a successful click that dispatched an uncanceled submit event, the driver waits up to ten seconds for a replacement document. The test owns confirmation prompts. The driver neither dismisses nor accepts them. It changes no Django test body, assertion, record or response. The Blood driver marks the outgoing document before a navigation and waits for a new, fully loaded document before reading the destination. This avoids a ChromeDriver error when checking an element owned by a discarded document. During a Django ordering test, Chrome returned from a column header click before the new results table was available. Both drivers now wait for a new document to finish loading after each sortable header click. They leave the sort order and table contents to the tests. A timeout fails the run. Popup controls select the new window by handle. Confirmed edits and filter changes wait for the replacement document. The inline selector test waits for both JavaScript-generated titles to become visible before comparing their text. The calendar caption test visits all 85 locales in five sessions. It has a 120-second limit after one run exceeded the default 30 seconds. Other cases keep the default limit. There are no automatic retries.

To check the embedded resources independently, run this optional standard-library command from the repository root.

```sh
python3 scripts/check_browser_fixtures.py
```

Pass `--archive django.tar.gz` to work offline. The script checks the archive against `compatibility/uv.lock` and compares the bytes and declared digests of four compiled translation catalogs and three HTML templates. It also checks the valid and damaged PNG upload fixtures byte for byte. It re-derives the 12 month names and expected May 1984 captions from Django’s JavaScript catalogs for all 85 available locales. It reads tar members without extracting the archive or running Django.

The implementation and tests adapt Django’s `django/contrib/admin`, `django/views`, `tests/admin_changelist`, `tests/admin_inlines`, `tests/admin_widgets`, `tests/admin_views`, `tests/forms_tests` and `tests/view_tests`. Copyright Django Software Foundation and contributors. See [Django’s license](../compatibility/LICENSE.Django).
