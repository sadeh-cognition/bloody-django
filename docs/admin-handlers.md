# Configuring the optional admin handlers

The handlers below extend the [read-only admin portal](admin-view-review.md) and existing inline editor. They use SQLite, explicit application registrations and numeric row IDs. Installing a handler does not add routes to an existing application. Route each path to one handler behind the normal gateway, with host validation, session cookies and CSRF protection. Do not expose a dispatch function directly to the network.

## Staff links and shortcuts

Use [AdminAccessLinks.patterns](../framework/admin_access_links.blood) to register the index, login, logout and chosen `StaffView` endpoints. Send the resulting requests to `dispatch`. The renderer receives an active staff account. If a custom page requires further permissions, check them in that handler. A separate site access rule does not grant staff status.

For remote authentication, `LoginRequiredMiddleware.process_links` accepts a `LoginRedirectTrust` supplied by the operator. Set `return_origin` to the canonical validated application origin and allow only the exact authorities that host your login page. Keep `allow_http` and `allow_hostless_https` disabled in deployments. Never construct these settings from request headers, query arguments or form data.

An [AdminPortalModel](../framework/admin_view_review.blood) may use a unique non-null text column for `public_key`. The shortcut resolves this value within the registered model scope. The underlying change and history views still use numeric primary keys. Set `standard_urls` to false for a model whose navigation is handled entirely by the application. This removes its standard routes and links. Setting `form_scripts` to true adds JavaScript references to add and change pages. Serve the corresponding files at `/static/admin/js/` first. The portal's `debug` setting selects unminified assets. Registration does not install a static file server.

## User and group editor

Use [UserAdminPortal.new](../framework/admin_user_port.blood) for one database and mount. Its mutable permission catalog caches content types. Keep that state local to the same database. Install `auth_models()`, `auth_user_profile_model()`, `admin_user_dates()`, `auth_catalog_models()`, the catalog indexes and the admin log. Create permissions for the registered catalog. The [fixture](../framework/admin_user_port_tests.blood) shows the migration sequence. Its short-password policy is for the Django test data only.

`dispatch` takes a request, database and `DatabaseWrapper`. It requires a staff superuser. The editor supports user creation, edits, deletion and password changes, plus group creation and renaming. Group membership and permission selections are read-only. The session data used for messages must be a JSON object. Use `detach_models` for dependent models that should retain their rows without exposing an admin page. For example, `UserAdminPortal.new(detach_models: [album])?` lets the editor clear a nullable owner when deleting the user. Models registered on the portal receive the same treatment. The editor checks SQLite foreign keys in the transaction, follows the framework's own cascade relationships and returns HTTP 409 for an unsafe dependent cascade. A blocked deletion rolls back the audit entry and any updates. Keep foreign key enforcement enabled. Review database triggers separately.

The query tests observe actual SQL through the supplied wrapper. With a cold content type cache the user and group change forms run eight and six queries respectively. With a populated cache they run seven and five. These are counts for this test schema and session store.

## Nested deletion and related saves

Use [AdminCascadeReview.serve](../framework/admin_cascade_review_http.blood) for nested deletion previews. Register dependent models in `hidden` if they should have no route. Supply explicit parent and generic relation metadata. The collector checks each matching content type, including proxies sharing the same table. Unknown dependencies with related rows block the operation. Confirmation requires CSRF and `post=yes`. The handler reloads the actor and relationships in the write transaction and rejects a changed preview when a stamp was submitted. Direct confirmation is supported. Applications that require a prior preview must enforce that additional rule.

Use [AdminSite.save_related](../framework/admin_cascade_review_save.blood) for the standard add, change and list-edit routes of one registered parent and inline. Dispatch GET and POST through the same handler. The callback receives the saved parent and each child in the inline queryset, including unchanged children. Return field and value pairs for that child only. The handler requires child change permission and rejects duplicate or unwritable fields, primary keys and parent reassignment. It processes up to 1,000 child rows per request. The ordinary edits, related updates and audit writes share a transaction. Keep external side effects out of the callback.

## Check the user editor tests

Run the [negative controls](../scripts/admin_user_controls.py) on Linux with the pinned Blood toolchain. The output directory must be new.

~~~sh
work=$(mktemp -d)
python3 scripts/admin_user_controls.py framework "$work/results"
cat "$work/results/status.csv"
~~~

The script verifies the user editor sources, makes a disposable copy, runs all 19 editor tests, then disables five behaviors one at a time. It checks the exact failed test names, rejected or skipped tests and exit status, restores the file after each change and reruns the original suite. The controls cover the one-shot session message, validation errors, assigned permissions, deletion guard and case-only username change. Review the test expectations and update the script's source digests together when changing that suite.

Session messages reserve `_admin_added_user`. Opaque session data cannot carry a message and will cause the save to roll back. Case-insensitive conflicts use SQLite `NOCASE`, which does not provide full Unicode case folding. The deletion check assumes trusted schemas with single-column relationships to numeric ID fields.

## Test a generated application

The [generated project check](../scripts/check_apps.py) exercises staff documentation, trusted login redirects and user deletion through the public package. The default tests validate the CSRF submission before invoking the editor. A separate [gateway test](../scripts/consumer_admin_site_tests.blood) mounts an application-owned site layer that needs `PasswordEngine`. The pinned compiler requires the application to opt in to native code for that layer. The test changes the manifest only in a disposable copy. The generated default permissions stay unchanged.

The gateway test verifies that a nonstaff account and a submission without CSRF proof receive HTTP 403. An unknown dependent row causes HTTP 409 with no deletion or log entry. Declaring the owner relationship allows the same request to succeed. The test then checks the session identities, audit log and persisted SQL null value.

## Shared keys, permissions and inline forms

Use `AdminSharedKey.create` to create a derived SQLite table whose ID references the parent. Register both models and configure `AdminSite.shared_key`. An explicit field chooses an existing parent. Automatic parent creation is limited to a parent with no user-defined fields. The parent, children and history entries share one write transaction.

The optional `enabled` callback for `AdminSite.add_inline` receives the request, actor and previous parent state. Protected related rows block inline deletion. The admin checks view permission before showing a related object label. The normal middleware and CSRF gateway still apply.

`AdminForeignSelector` on an `AdminDisplayField` or `AdminListing` requires view permission on the target. Provide an application scope for the actor. The selector limits results to 1,000 choices and rechecks the submitted value in the write transaction. `ModelAdmin.relation_form` chooses ordinary or autocomplete widgets for registered relations. `ModelAdmin.log_deletions` records a materialized selection through `AdminLogManager`.

`InlineAddLayout` renders GET forms. Its optional diagnostics report unresolved output expressions in the current renderer. They do not trace every condition, filter or nested template.

## Relation filtering and record editing

`AdminSite.relation_page` handles a read-only GET route for declared relationships. Its result exposes IDs and labels. Send rejected filters from `AdminRelationPage.security` to your security log. `AdminSite.edit_choice` supports up to 1,000 choices for a foreign key or many-to-many selector. It rechecks allowed IDs under the write lock and logs changed labels. A selector proxy must be a registered representation and grants no additional access.

Use `AdminSite.formsets_if` or the change callback on `add_inline` to select forms using the instance as it was before editing. The callback sees no instance on add. With `register_integer_key`, the editable key must be a positive SQLite integer primary key. Changing it creates a separate row and requires permission to add.

`AdminUserProxy` restricts staff access to non-staff accounts. Install `auth_models()`, `account_attribute_model()`, `admin_user_dates()` and the admin log. Configure explicit proxy permissions. An edit verifies any supplied current password and cannot reset credentials. Keep the fixture's short password minimum out of a deployment. Both the proxy and the record lists show the first 100 rows.

`AdminRecordView.serve` handles simple records. Its optional access callback replaces the default permission decision for active staff. Treat this callback as a grant of authority. Deletion previews can reveal a link to a user with permission for every item in the graph even when the labels are hidden. Optional notifications go to a local outbox after commit. This writer is intended for top-level transactions. Use `AdminSite` for editable inlines and raw ID fields.

`UserAdminPortal.password_document` delegates to the credential editor. `AdminFormLayout.read` renders GET forms. Applications handle POST and must escape model-derived values in their HTML callbacks. The renderer uses a changelist search field in place of the browser-side navigation filter. Dates depend on the supplied time zone and locale.

Use `python3 scripts/admin_display_controls.py framework /tmp/admin-display-receipt` with a fresh directory for five isolated negative controls. The success notice check compares the entire message so a matching link elsewhere on the page cannot satisfy it.
