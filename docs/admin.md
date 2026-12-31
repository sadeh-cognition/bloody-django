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

`site.register(model)?` uses the default model label and ID. `get_model_admin(model)?` returns a copy of the saved options. Use `is_registered`, `len`, `unregister`, `register_many` and `unregister_many` to maintain the registry. A failed batch leaves it unchanged. Registration rejects duplicate table names, invalid schemas and the reserved login and logout routes.

## Check the configuration

Run `site.check()` after registering all models so checks can resolve related registrations. `site.check_admin(model, options)` checks one proposed configuration against the current site. Diagnostics contain `id`, `obj`, `msg` and `hint`. The view refuses invalid configurations with `bsqlite.Error.Usage`. Show the diagnostics to the developer during application setup.

Supported Django diagnostics include invalid raw ID and autocomplete relations, missing related registrations and search fields, duplicate form fields or fieldsets, invalid ordering, unknown read-only columns, invalid list columns and links, and conflicts between editable fields and links. Blood enforces the types of options at compilation. Briar adds `admin.B001` for unknown form fields, `admin.B002` for invalid search fields and `admin.B003` for page sizes outside 1 through 1,000. See [check cases](../framework/admin_checks_tests.blood) and [registration cases](../framework/admin_registration_tests.blood).

## List and edit records

- Staff need the matching `table.view`, `table.add`, `table.change` or `table.delete` permission. A list edit requires view and change. Related columns and suggestions require view permission on the target. An unauthorized related column renders blank.
- Use `pk` or `id` for the primary key. `author__name` follows one foreign key to a registered model and fetches the page's related rows in one query per related column. `__str__` renders the table name and ID. An empty link list selects the first column. `.None` disables column links.
- Search splits `q` on spaces. Each term must match at least one configured text field. Exact filters use `filter_<field>` parameters. Prefix a local ordering field with `-` for descending order. Primary key order breaks ties.
- `fields` and `fieldsets` determine the editor's writable candidates. Excluded and read-only fields never enter the bound form, even when submitted manually. Supply defaults for required columns omitted from the add form. List edits save one row per submission and bind only `list_editable` fields.
- Foreign keys use numeric IDs. `raw_id_fields` validates that the declared fields are relationships. `autocomplete_fields` adds a local suggestion list containing the first 50 related IDs and labels from the target's search fields. Additional IDs can be entered directly.

This implementation uses SQLite and the framework's single integer primary key. It has no remote autocomplete endpoint, arbitrary Python callables, model decorators, nested inline editors, many-to-many widgets, bulk actions or change history. Its checks cover supported model options. They do not inspect Python middleware, templates or installed apps.
