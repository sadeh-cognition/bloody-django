# Register models for administration

`AdminSite` owns an explicit registry for one application. It has no process-wide default and never scans the database. Keep one site configuration per set of views. The existing `admin_view(req, mut db, models)?` shortcut creates a site using the original all-column display, first text field search and 50-row page size.

## Configure a site

Using the `Book` and `Category` models from the [database guide](database.md), build an administration site independently of the connection.

```blood
let site = AdminSite.new("library")
site.register(Category.model(), ModelAdmin {
    name: "CategoryAdmin",
    list_display: ["name"],
    search_fields: ["name"],
})?
site.register(Book.model(), ModelAdmin {
    name: "BookAdmin",
    list_display: ["title", "category_id__name", "votes", "published"],
    list_display_links: .Some(["title"]),
    list_editable: ["published"],
    ordering: ["-votes", "title"],
    search_fields: ["title"],
    list_filter: ["published"],
    list_per_page: 25,
    fieldsets: [("Book", ["title", "category_id"]), ("Status", ["votes", "published"])],
    autocomplete_fields: ["category_id"],
    readonly_fields: ["votes"],
    save_on_top: true,
})?
assert site.check().is_empty()
```

Call `admin_patterns(mut routes)` in the site's route provider. Dispatch resolved `admin:` routes with `site.view(req, mut db)?`. Use the standard request pipeline for sessions and CSRF validation. Migrate `auth_models()` alongside the registered models. See the [complete integration test](../framework/admin_view_tests.blood) for database setup, sign-in, permissions, fieldsets and saves.

`site.register(model)?` uses the default model label and ID. `site.register(model, options, .Some(["name"]), .Some(["id","name"]))?` overrides search fields and list columns on the registered copy. Omitting either override keeps the original value. `get_model_admin(model)?` returns a copy of the saved options. Use `is_registered`, `len`, `unregister`, `register_many` and `unregister_many` to maintain the registry. A failed batch leaves it unchanged. Registration rejects duplicate table names, invalid schemas and the reserved login and logout routes.

## Check the configuration

Run `site.check()` after registering all models so checks can resolve related registrations. `site.check_admin(model, options)` checks one proposed configuration against the current site. Diagnostics contain `id`, `obj`, `msg` and `hint`. The view refuses invalid configurations with `bsqlite.Error.Usage`. Show the diagnostics to the developer during application setup.

Supported Django diagnostics include invalid raw ID and autocomplete relations, missing related registrations and search fields, duplicate form fields or fieldsets, invalid ordering, unknown read-only columns, invalid list columns and links, and conflicts between editable fields and links. Blood enforces the types of options at compilation. Briar adds `admin.B001` for unknown form fields, `admin.B002` for invalid search fields, `admin.B003` for page sizes outside 1 through 1,000 and `admin.B004` for an unavailable history label. See [check cases](../framework/admin_checks_tests.blood) and [registration cases](../framework/admin_registration_tests.blood).

## List and edit records

- Staff need the matching `table.view`, `table.add`, `table.change` or `table.delete` permission. Change permission also grants view and history access. A list edit requires change permission. Related columns and suggestions require view permission on the target. An unauthorized related column renders blank.
- Use `pk` or `id` for the primary key. `author__name` follows one foreign key to a registered model and fetches the page's related rows in one query per related column. `__str__` renders the table name and ID. An empty link list selects the first column. `.None` disables column links.
- Search splits `q` on spaces. Each term must match at least one configured text field. Exact filters use `filter_<field>` parameters. Prefix a local ordering field with `-` for descending order. Primary key order breaks ties.
- `fields` and `fieldsets` determine the editor's writable candidates. Excluded and read-only fields never enter the bound form, even when submitted manually. Supply defaults for required columns omitted from the add form. List edits save one row per submission and bind only `list_editable` fields.
- Foreign keys use numeric IDs. `raw_id_fields` validates that the declared fields are relationships. `autocomplete_fields` adds a local suggestion list containing the first 50 related IDs and labels from the target's search fields. Additional IDs can be entered directly.

## Track changes

Follow **History** on the change form or list to open `/admin/<model>/<id>/history/`. Staff with view or change access see the latest 50 events per page, including UTC time, username and the operation. A missing or deleted object returns 404. The dashboard lists the signed-in user's ten latest actions on registered models they can currently view. Admin responses carry private, no-store cache directives.

Admin additions, form edits, list edits and deletions write a log record in the same SQLite transaction as the underlying change. A failed log write rolls back the edit. The record includes the actor ID, Unix timestamp in seconds, table name, object ID, display label, action flag and change message. Default labels use the table name and ID. To record a recognizable public label, set `object_label: "title"` on `ModelAdmin`. Labels are truncated to 200 Unicode characters. Choose a field safe to retain even after deletion. Generated change messages list field names and omit old and new values.

Briar creates its private `briar_admin_log` table and two indexes inside the first admin write transaction. Reads leave untouched databases unchanged. To provision the table ahead of time, run `install_admin_log(mut db)?` after migrating the authentication models. Keep this table separate from application migrations. The actor foreign key cascades log deletion when an account is deleted. Table renames do not rewrite existing log records. Direct SQL and regular model writes bypass the admin log. This is application history and has no tamper protection or automatic retention limit.

**A full rollback to migration zero also removes the private admin log when the current snapshot owns `auth_user`.** The cleanup runs in the same transaction as the schema reversal. It checks the generated table and both indexes, and stops on unrecognized definitions, additional indexes, triggers or external references. A schema without `auth_user` leaves the private table alone. Partial reversals keep history when the actor table survives. Back up the log before removing models. A recreated table can reuse object IDs and show earlier entries for the same table and ID. See [rollback tests](../framework/admin_rollback_tests.blood).

For trusted application code, `site.recent_actions(mut db, user, limit)?` reads visible dashboard events. `admin_log_actions(mut db, actor_id, model, objects, flag, message)?` records up to 4,000 `(id, label)` pairs in a single insert on an initialized database. Use `ADMIN_ADDITION`, `ADMIN_CHANGE` or `ADMIN_DELETION`. Call this low-level API inside the same transaction as the underlying change. The caller must enforce authorization. Plain messages and common Django JSON change messages render in English. See [history tests](../framework/admin_history_tests.blood), [log API tests](../framework/admin_log_tests.blood) and [permission tests](../framework/admin_permissions_tests.blood).

This implementation uses SQLite and the framework's single integer primary key. It has no remote autocomplete endpoint, arbitrary Python callables, model decorators, nested inline editors, many-to-many widgets or bulk actions. Its checks cover supported model options. They do not inspect Python middleware, templates or installed apps.
