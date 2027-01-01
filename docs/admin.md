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
- Use `q` for word or quoted phrase searches. Use `filter_<field>` or `<field>__exact` for exact list filters. Repeated values on the same field combine with OR.
- Registered filters also accept range and null lookups. `AdminSite.filtered_change_list` takes explicit `AdminListFilter` definitions for choice, boolean, empty, date and related-object menus. Use `AdminListFilter.for_date` with a request time zone to calculate date boundaries. Inspect `AdminChangeList.filters` for the available links and selected choices. Database-generated menus are limited to 200 choices. Related labels require permission to view the related model.
- `fields` and `fieldsets` determine the editor's writable candidates. Excluded and read-only fields never enter the bound form, even when submitted manually. Supply defaults for required columns omitted from the add form. List edits bind only `list_editable` fields.
- Foreign keys use numeric IDs. `raw_id_fields` validates relation types and adds [raw-ID lookups](admin-widgets.md) for registered targets the actor can view. `autocomplete_fields` adds a local suggestion list containing the first 50 related IDs and labels from the target's search fields. Additional IDs can be entered directly.

## Search and pagination

Each term must match at least one configured search field. The default lookup is case-insensitive substring search under SQLite's LIKE rules. Use `^name` for prefix matches, `=name` for case-insensitive equality and `age__exact` for exact text comparison of a number. Other explicit lookups include `iexact`, `icontains`, `istartswith` and `iendswith`. User input is bound as a value and wildcard characters are escaped. Add `search_help_text` to explain the fields to staff.

A forward foreign key such as `publisher__name` requires a registered publisher model. Register reverse relations explicitly. For example, if `book.publisher` points to a publisher, configure the publisher admin with `search_fields: ["books__title"]` and `search_relations: [AdminSearchLink.children("books",book,"publisher")]`. Use `AdminSearchLink.many("members",membership)` for a `ManyToMany` relation. Search joins reuse each path once, so two conditions on a child must match the same child. Unauthorized targets cannot contribute matches. The outer query returns each base record once. Search spans one relationship and accepts at most 4,096 bytes, 128 distinct terms, 64 searchable fields and 900 bound search parameters.

`AdminSite.change_list(mut db,actor,query,params)?` returns the page, total, counts, ordering and diagnostic messages for an authorized staff account. Supply an unsliced base queryset to restrict the rows before applying search terms. Set `show_full_result_count` to false to omit the extra total query. The generated view uses an unrestricted base for registered models. It has no row-level permission hook.

Column links set `o` to zero-based indices separated by periods. Use `-` for descending order. Otherwise the admin uses its configured ordering, the base query ordering or the supplied `model_ordering`. A descending primary key breaks ties unless a unique non-null column is already present. Both `page` and `p` select one-based pages. `p` rejects out-of-range page numbers when pagination is active. The Show all link respects `list_max_show_all`, default 200 and maximum 10,000 rows.

A registration can supply an optional `ordering_for` function as the fifth argument to `register`. It receives a `User` and returns a list of field names. It applies to lists and related suggestions. Explicit column links still take precedence. For a typed field expression, use `config.order_by_f(F.field("rank"),true,.Last)?`. This accepts SQLite's native null placement for simple columns, ascending with nulls first or descending with nulls last.

Use `site.ordered_scope(user,query)?` to apply the registered ordering to an authorized queryset. For a single or multiple choice control, `site.related_field(user,model,multiple,["name"])?` applies admin ordering before the default model order. The optional fifth argument supplies a custom queryset and takes precedence over both. These helpers preserve query filters. The caller must enforce access to its queryset.

## Search related records from a client

Add `admin_patterns(mut routes,true)` to reserve the GET route `/admin/autocomplete/`. Leave the second argument out if you already use `autocomplete` as a model name. Configure each lookup after registering the source and target models.

```blood
site.autocomplete(article,"publisher",AutocompleteOptions { text: "name" })?
```

With a site label of `news`, a client can request `/admin/autocomplete/?app_label=news&model_name=article&field_name=publisher&term=press&page=1`. The response contains a `results` array of string `id` and `text` fields and a `pagination.more` flag. Pages contain up to 20 results. The target needs search fields. Results use its admin ordering and the active staff account must have target view or change access. The generated editor still uses local suggestions.

Optional `AutocompleteOptions` settings include a unique non-null `to_field` for the output key, a list of `extra` columns and a `limit_choices_to` query condition. All configured columns are available to staff who can view the target. Expose only suitable fields. The key used to save a foreign key remains an integer ID. Removing either registration also removes the lookup.

## Edit multiple records

The generated form submits the visible primary keys and editable values as a single transaction. It uses row stamps to detect changes since rendering. A stale page returns 409. Invalid fields, duplicate IDs, missing rows, revoked permissions and failed history writes roll back the batch. Oversized pages fall back to individual row forms. The threshold assumes the standard 1,000-field request limit. Choose a smaller page size if your gateway has a lower limit.

Use `AdminSite.save_list(mut db,actor,scope,data)?` to apply the same checks to an application-defined queryset. Pass `form-TOTAL_FORMS` and `form-INITIAL_FORMS` with the same count, `form-0-id`, `form-0-<field>` and the corresponding names for each index. The return value contains only changed IDs. Only existing records in the supplied scope can be updated. Custom submissions that omit `form-0-.stamp` and the corresponding stamps for other rows do not detect concurrent changes. A stamp is a conflict check. Authorization always uses the account and database.

## Model options from JSON

`site.register_json(model,source,"BookAdmin")?` accepts a trusted JSON object up to 64 KiB, checks its types, then validates field names against the model before registering it. Type failures include the option name, the admin class label and the diagnostic code. An invalid registration leaves the site unchanged. Use `ModelAdmin.from_json(source)?` to validate the input syntax separately. Unknown keys, duplicates and empty explicit field allowlists are rejected. Keep this configuration outside the request body.

```json
{
  "fields": ["title", "state"],
  "list_display": ["title", "state"],
  "list_display_links": ["title"],
  "search_fields": ["title"],
  "list_per_page": 50,
  "save_as": true,
  "save_as_continue": false
}
```

With `save_as` enabled, a user with add permission can create a new record from submitted form values. The original stays unchanged. After the copy, the default redirect opens the new record for users with change permission. Set `save_as_continue` to false to return to the list. A validation failure keeps the form in copy mode. Add-only users cannot read an existing record through this operation.

## Edit child records

Register both models before attaching a child editor. In this example each article has a foreign key called `section`.

```blood
let site = AdminSite.new()
site.register(section)?
site.register(article)?
let options = InlineAdmin.from_json(r#"{"fk_name":"section","fields":["title"],"extra":3}"#)?
site.add_inline(section,article,options)?
```

The child model's editable fields constrain the inline field list. The relationship comes from the registered foreign key. Additional foreign keys require a separate custom form. Only one editor per child model and parent is supported. For a self-reference, register the model once and pass it as both arguments. Use `options.factory(parent,child)?` when you need the underlying [model formset](model-formsets.md) outside the admin.

The editor accepts `ordering` and `model_ordering` lists, in that priority order. Primary key order is the default and breaks ties. The editor includes a fingerprint of the original set. The commit rechecks the staff session and parent grant under the writer lock, validates the child forms against the final parent, and checks child add, change and delete permissions. The parent, child rows and history commit together. A stale selection or late database error rolls back all writes. The fingerprint detects concurrent changes. It grants no permissions.

A child with only view access appears read-only. Staff with change permission on the parent may add or remove children according to the child permissions. Without child change permission, existing values come from the database, and posted edits to those values are ignored. Staff with add permission but no view access only see blank forms. Nested editors, multiple relationships to the same child and many-to-many controls remain unsupported. Keep form counts within the configured gateway limits.

Set `view_on_change: true` on a `ModelAdmin` or in its JSON configuration to let staff with view permission open a read-only change page. The default still requires change permission to open that page. Writes require the relevant grant in both modes.

## Confirm a deletion

The single-object confirmation uses `site.deleted_objects(mut db, actor, model, ids)?`. The resulting plan lists related rows, counts by model, missing delete permissions and protected records. The SQLite collector follows cascading foreign keys, counting a row only once even in a cycle. It stops at 500 records or 64 relationships deep. A dependent on an unregistered model, an unsupported foreign key target, or a reference without a cascade blocks the operation. Related record labels require view access.

The server checks the plan and all required permissions again inside the transaction. A changed confirmation fingerprint produces HTTP 409. A direct POST without the fingerprint is supported for existing clients and omits the stale confirmation check. Inline and bulk deletes refuse records with dependents.

## Bulk actions

See [bulk actions](admin-actions.md) for site and model registration, snapshot validation, selection limits and transaction behavior. Existing sites opt in explicitly.

## Track changes

Follow **History** on the change form or list to open `/admin/<model>/<id>/history/`. Staff with view or change access see the latest 50 events per page, including UTC time, username and the operation. A missing or deleted object returns 404. The dashboard lists the signed-in user's ten latest actions on registered models they can currently view. Admin responses carry private, no-store cache directives.

Admin additions, form edits, list edits and deletions write a log record in the same SQLite transaction as the underlying change. A failed log write rolls back the edit. The record includes the actor ID, Unix timestamp in seconds, table name, object ID, display label, action flag and change message. Default labels use the table name and ID. To record a recognizable public label, set `object_label: "title"` on `ModelAdmin`. Labels are truncated to 200 Unicode characters. Choose a field safe to retain even after deletion. Generated change messages list field names and omit old and new values.

Briar creates its private `briar_admin_log` table and two indexes inside the first admin write transaction. Reads leave untouched databases unchanged. To provision the table ahead of time, run `install_admin_log(mut db)?` after migrating the authentication models. Keep this table separate from application migrations. The actor foreign key cascades log deletion when an account is deleted. Table renames do not rewrite existing log records. Direct SQL and regular model writes bypass the admin log. This is application history and has no tamper protection or automatic retention limit.

**A full rollback to migration zero also removes the private admin log when the current snapshot owns `auth_user`.** The cleanup runs in the same transaction as the schema reversal. It checks the generated table and both indexes, and stops on unrecognized definitions, additional indexes, triggers or external references. A schema without `auth_user` leaves the private table alone. Partial reversals keep history when the actor table survives. Back up the log before removing models. A recreated table can reuse object IDs and show earlier entries for the same table and ID. See [rollback tests](../framework/admin_rollback_tests.blood).

For trusted application code, `site.recent_actions(mut db, user, limit)?` reads visible dashboard events. `admin_log_actions(mut db, actor_id, model, objects, flag, message)?` records up to 4,000 `(id, label)` pairs in a single insert on an initialized database. Use `ADMIN_ADDITION`, `ADMIN_CHANGE` or `ADMIN_DELETION`. Call this low-level API inside the same transaction as the underlying change. The caller must enforce authorization. Plain messages and common Django JSON change messages render in English. See [history tests](../framework/admin_history_tests.blood), [log API tests](../framework/admin_log_tests.blood) and [permission tests](../framework/admin_permissions_tests.blood).

This implementation uses SQLite and the framework's single integer primary key. It has no Select2 widget, arbitrary Python callables, model decorators, nested inline editors or many-to-many widgets. Its checks cover supported model options. They do not inspect Python middleware, templates or installed apps.
