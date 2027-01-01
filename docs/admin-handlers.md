# Configuring the optional admin handlers

The handlers below extend the [read-only admin portal](admin-view-review.md) and existing inline editor. They use SQLite, explicit application registrations and numeric row IDs. Installing a handler does not add routes to an existing application. Route each path to one handler behind the normal gateway, with host validation, session cookies and CSRF protection. Do not expose a dispatch function directly to the network.

## Staff links and shortcuts

Use [AdminAccessLinks.patterns](../framework/admin_access_links.blood) to register the index, login, logout and chosen `StaffView` endpoints. Send the resulting requests to `dispatch`. The renderer receives an active staff account. If a custom page requires further permissions, check them in that handler. A separate site access rule does not grant staff status.

For remote authentication, `LoginRequiredMiddleware.process_links` accepts a `LoginRedirectTrust` supplied by the operator. Set `return_origin` to the canonical validated application origin and allow only the exact authorities that host your login page. Keep `allow_http` and `allow_hostless_https` disabled in deployments. Never construct these settings from request headers, query arguments or form data.

An [AdminPortalModel](../framework/admin_view_review.blood) may use a unique non-null text column for `public_key`. The shortcut resolves this value within the registered model scope. The underlying change and history views still use numeric primary keys. Set `standard_urls` to false for a model whose navigation is handled entirely by the application. This removes its standard routes and links. Setting `form_scripts` to true adds JavaScript references to add and change pages. Serve the corresponding files at `/static/admin/js/` first. The portal's `debug` setting selects unminified assets. Registration does not install a static file server.

## User and group editor

Use [UserAdminPortal.new](../framework/admin_user_port.blood) for one database and mount. Its mutable permission catalog caches content types. Keep that state local to the same database. Install `auth_models()`, `auth_user_profile_model()`, `admin_user_dates()`, `auth_catalog_models()`, the catalog indexes and the admin log. Create permissions for the registered catalog. The [fixture](../framework/admin_user_port_tests.blood) shows the migration sequence. Its short-password policy is for the Django test data only.

`dispatch` takes a request, database and `DatabaseWrapper`. It requires a staff superuser. The editor supports user creation, edits, deletion and password changes, plus group creation and renaming. Group membership and permission selections are read-only. The session data used for messages must be a JSON object. Register nullable links to users for the editor's set-null behavior. Unregistered relations follow their declared SQL rules. Check all dependent tables before enabling deletes.

The query tests observe actual SQL through the supplied wrapper. With a cold content type cache the user and group change forms run eight and six queries respectively. With a populated cache they run seven and five. These are counts for this test schema and session store.

## Nested deletion and related saves

Use [AdminCascadeReview.serve](../framework/admin_cascade_review_http.blood) for nested deletion previews. Register dependent models in `hidden` if they should have no route. Supply explicit parent and generic relation metadata. The collector checks each matching content type, including proxies sharing the same table. Unknown dependencies with related rows block the operation. Confirmation requires CSRF and `post=yes`. The handler reloads the actor and relationships in the write transaction and rejects a changed preview when a stamp was submitted. Direct confirmation is supported. Applications that require a prior preview must enforce that additional rule.

Use [AdminSite.save_related](../framework/admin_cascade_review_save.blood) for the standard add, change and list-edit routes of one registered parent and inline. Dispatch GET and POST through the same handler. The callback receives the saved parent and each child in the inline queryset, including unchanged children. Return field and value pairs for that child only. The handler requires child change permission and rejects duplicate or unwritable fields, primary keys and parent reassignment. It processes up to 1,000 child rows per request. The ordinary edits, related updates and audit writes share a transaction. Keep external side effects out of the callback.
