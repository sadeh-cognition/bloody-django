# Model permissions and custom login schemas

This optional SQLite extension works with Briar’s [accounts and groups](permissions.md) and [authentication backends](backends.md). It adds model metadata, database-backed permission records, explicit proxy migrations and a login lookup for a custom user table. The Polls demo keeps its existing tables, admin checks and login flow.

## Register models and create permissions

For a new database, include the two catalog models in the application's [migration](database.md). For an existing application, append them to a new snapshot. Preserve all prior migration snapshots. Run `ensure_catalog_indexes` after migration and after any rebuild of these tables. It adds composite uniqueness constraints for each content type and for each codename within a type.

```blood
let tables = auth_models()
tables.append_cloned(auth_catalog_models())
db_migrate(mut db,[Migration { version: 1, models: tables }],1)?
ensure_catalog_indexes(mut db)?

let article = CatalogModel {
    app_label: "news",
    name: "Article",
    permissions: [("publish_article","May publish an article")],
}
let catalog = PermissionCatalog.new([article.clone()])?
let added = catalog.create_permissions(mut db)?
```

Use trusted definitions from application code. Each model gets `add`, `change`, `delete` and `view` permissions plus its custom entries. For example, `news.view_article` has the display name `Can view article`. To omit the four defaults, pass `defaults: []`. Repeating `create_permissions` adds only missing entries and preserves existing labels and grants. `added` counts newly created permissions. During a migration, pass `.Some(installed_models)` to skip work until both tables exist in the migration state.

Use `model.check_name()` and `model.check_permissions()` for detailed diagnostics about length limits, clashes and duplicates. Registration validates app and model identifiers, rejects cyclic proxy chains and checks that every grant key identifies one model unambiguously. App and model names use ASCII letters, digits and underscores with a nonnumeric first character. The underlying grant store limits the combined key to 200 bytes. Each model may specify a human-readable `verbose_name` and `app_verbose_name`.

## Grant and check access

Only an authorized management command or trusted administrator should change assignments. The library does not check the operator’s authority. For an existing integer `group_id` and a logged-in `user`, a group permission works like this.

```blood
let p = catalog.permission(mut db,"news.publish_article")? ?? fail bsqlite.Error.NotFound
let _ = catalog.assign(mut db,.Group(group_id),p)?
let can_publish = catalog.allows(mut db,user,p.code())?
let inherited = catalog.permissions(mut db,user,.Groups)?
let _ = catalog.assign(mut db,.Group(group_id),p,false)?
```

Use `.User(user_id)` for a direct grant. `assign` verifies the current ID, model and codename in the same transaction as the write. Fetch a new permission after a migration. The existing `User.can` also sees these grants. `allows` first checks the code exists in the catalog. `permissions` enumerates catalog keys for active accounts and includes every recorded permission for active superusers. An optional scope selects `.Direct`, `.Groups` or `.All`. The built-in database backend has no object-specific grants.

The admin uses exact `table.action` keys. Granting `news.change_article` does not automatically grant the admin key `news_article.change`. If a custom model needs to share the admin's keys, use an explicit mapping in trusted application code and account for the difference when revoking access.

Use `chain.with_perm(mut db,p.code())?` or `p.users(mut db,chain)?` for reverse lookup. Explicitly select a backend when several are configured. The database backend deduplicates users with multiple grants. A custom backend can supply a `PermissionSelector` callback which receives each candidate, the parsed code and `PermissionQuery`. A custom backend without that callback returns no users. The custom selector loads candidates into memory and is intended for small user directories.

## Content types and proxy changes

`catalog.get_for_model(mut db,article)?` returns a persistent content type with an integer ID and an `(app_label, lower-case model name)` natural key. `get_for_models` returns one entry per input in the requested order. Each batch accepts up to 200 descriptors. `create_content_types` creates a batch for a registered set of up to 200 models. Metadata lookups share a per-manager cache across ID, natural key and model access.

**Keep each catalog instance bound to one database.** Create a separate manager for a different connection or database. Use `clear_cache()` after external metadata changes. In-transaction lookups bypass the cache, so rolled-back rows cannot enter it. `lookup_queries()` counts SQL lookups and inserts by this content-type manager, excluding transaction control and permission queries.

```blood
let featured = CatalogModel {
    app_label: "showcase",
    name: "Featured",
    concrete: "news.article",
}
let catalog = PermissionCatalog.new([article.clone(),featured.clone()])?
let base_type = catalog.get_for_model(mut db,featured)?
let proxy_type = catalog.get_for_model(mut db,featured,false)?
```

New installations create separate proxy permissions directly with `create_permissions`. A legacy installation might already have `add_featured` assigned to the concrete type. In that case run `catalog.move_proxy(mut db,featured.key())?` **before** creating any missing permissions. Pass `true` as the final argument to reverse the move. The migration keeps permission row IDs and translates direct and inherited grant keys when the app label changes. It preflights the declared permissions and reports the number of moved entries and updated grants. Review a nonempty `warning` before continuing. A conflicting destination, ambiguous source or overlapping declaration can prevent the entire move.

`stale(mut db,installed_apps)?` lists obsolete content types. Include labels for installed apps with no current model definitions. Pass `true` as the final argument to include removed apps. Review the candidates against a complete registry, then pass the approved items to `remove_stale`. It accepts an optional confirmation callback. Omission approves all supplied items. The operation rechecks each identity, refuses to delete assigned permissions, and rolls back on conflict. Unassigned permission rows cascade on removal. This API has no general collector for unrelated application objects. Check other foreign-key dependencies before deletion.

## Authenticate a custom login field

`AuthUserRegistry` resolves a configured `app.Model` label among explicit `AuthUserSchema` values. The default label is `auth.User`. A schema describes a real SQLite table with an integer `id`, unique text login column, password hash and normally a Boolean activity flag. For an existing `members` model with a unique `email` field, the following code accepts an email credential.

```blood
let member = AuthUserSchema {
    schema: members.constraints(),
    label: "accounts.Member",
    username_field: "email",
    required_fields: ["date_of_birth"],
}
let registry = AuthUserRegistry {
    installed: [AuthUserSchema.standard(),member],
    selected: "accounts.Member",
}
let spec = registry.get_user_model()?
let lookup = IdentityLookup { model: spec }
let identity = lookup.authenticate(mut db,[("email",email.clone()),("password",password.clone())])?
```

The lookup requires `std.sys.Fs` and Briar’s existing libsodium `PasswordEngine`. It uses parameterized SQL, validates field names against the configured model and checks at most two rows. A missing account incurs a password hash operation. This mitigates a simple timing difference and makes no constant-time request guarantee. Duplicate credentials, ambiguous rows and inactive accounts fail authentication. Specify `active_field: ""` only for a table that genuinely lacks this field. Use the existing `hash_password` format and apply the application's password validation policy when provisioning records.

`spec.check()` accepts a unique field or an unconditional single-column unique constraint. A conditional constraint cannot guarantee unique login names. `check(true)` reports nonuniqueness as a warning for a custom backend. The built-in lookup still requires uniqueness. `load_required_fields` accepts a JSON array of strings for configuration validation. The registry does not provision custom accounts or enforce those fields during writes.

A successful lookup returns a `CatalogIdentity` containing the model label, primary key and login name. Keep the model label with that key. The same integer can identify a different person in `auth_user`. Built-in sessions, account recovery and group grants remain tied to `auth_user`. Custom identities require their own explicit integration with those services.

## Verification

Run the focused checks from `framework/`.

```bash
blood check --frozen --all-errors auth_catalog*.blood
blood test --frozen --engine native auth_catalog*_tests.blood
blood lint --frozen auth_catalog*.blood
```

The Django 5.2.20 ports use the source labels from `auth_tests` and `contenttypes_tests`. They exercise real in-memory SQLite databases. Tests of Python backend import failures use lookup failures in the explicit Blood backend registry. The authentication work-count test uses the installed password service. This extension does not implement Python class loading, arbitrary polymorphic foreign keys or Django's migration graph.
