# Model checks before migration

Use `Migration.check_models()` to review one complete SQLite schema snapshot without opening a database. Use `checked_migrate` to run the same checks on **all supplied snapshots**, including versions after the target, before starting `db_migrate`. This wrapper is opt-in. Existing `db_migrate` callers and the default CLI retain their current behavior.

```blood
let author = Model { table: "author", fields: [
    Field { name: "name", kind: .Text, max_length: 80 },
] }
let book = Model { table: "book", fields: [
    Field { name: "author_id", kind: .Foreign("author") },
    Field { name: "title", kind: .Text },
] }
let index = DbIndex { table: "book", name: "book_author_title", fields: ["author_id", "title"] }
let step = Migration { version: 1, models: [author, book], indexes: [index] }
let diagnostics = step.check_models()
assert !model_errors(diagnostics)
let warnings = checked_migrate(mut db, [step], 1)?
```

The enclosing function needs `std.sys.Fs` and must handle `bsqlite.Error` and `ModelPreflightError`. The latter has a single variant, `Invalid(version, diagnostics)`. Preflight stops at the first failing version and runs no SQL when a snapshot fails the checks. On success it returns the warnings in history order. Every diagnosis has `id`, `level` (`.Error` or `.Warning`), `obj` (model or model and field name), `msg` and an optional correction in `hint`. Use `level` to decide severity. For example Django's `fields.E010` for a shared JSON default is a warning.

Checks cover the native renderer, table and index name collisions, field references and foreign targets. The wrapper also enforces Django naming conventions such as the 30-character index limit, which is stricter than SQLite. Normal migration validation still handles ledger state, versions, rename hints and data backfills. A successful preflight cannot guarantee that existing rows will satisfy new constraints.

## Checking richer declarations

`Model.check_schema(others)` validates one native model against an explicit catalog. `Model.specification()`, `Field.specification()`, `DecimalField.specification(name)` and `DbIndex.specification()` expose editable declarations. For example the native foreign column `author_id` maps to the field name `author` and retains its physical column. Native relations suppress automatic reverse names because Briar uses explicit reverse paths.

```blood
let target = ModelSpec { name: "Author", fields: [
    FieldSpec { name: "slug", kind: .Char, max_length: .Integer(40), unique: true },
] }
let entry = ModelSpec { name: "Entry", fields: [
    FieldSpec { name: "author", kind: .ForeignKey, target: "Author",
        to_field: "slug", on_delete: .SetNull },
], ordering: ["author__slug"] }
let issues = entry.check([target])
assert issues.len() == 1 && issues[0].id == "fields.E320"
```

Make the foreign key nullable or choose another deletion rule to fix this example. The catalog belongs to the call. Supply each target and every model whose reverse names may compete with the model under review. Use qualified target names when more than one app has the same model name. `FieldSpec.check(owner)` alone evaluates ordinary options. Run `ModelSpec.check(catalog)` for relationships, ordering, unique groups, generated columns and indexes. For untyped JSON configuration, `check_ordering` and `check_unique_together` accept `std.json.Value` and report malformed containers.

The default `ModelBackend` models contemporary SQLite. It reports column and table comments and covering indexes as unsupported. Supply a custom `unsupported` list to evaluate a different feature profile. `required` suppresses corresponding unsupported-feature diagnostics for models that are already restricted to capable backends. Checks do not probe a live server.

Richer declarations are for validation only. They do not add storage types, generated columns, Python model classes, file uploads, migrations, implicit through tables or reverse accessors to the database engine. This subset does not model Django's global app registry, inheritance hierarchy, Python callable introspection, custom through models, composite foreign objects or arbitrary SQL expression validity. Set `inherited` explicitly for nonlocal fields and list registered transform names on `FieldSpec.transforms`. Function and validator names describe declarations and are never executed.

## Verification

Run `blood test --frozen --engine native model_check*tests.blood` in the framework package. The named Django 5.2.20 ports compare diagnostics including severity, object, message and hint or require a clean result. SQLite-specific expectations use the supported feature branch. Additional native tests check a failed later snapshot against an empty database, successful apply and rollback with a foreign key and an index, advisory warnings, ordering paths, Unicode length and backend capability overrides.
