# SQLite constraints

Use `Model.constraints` to attach checks and uniqueness rules to a model. The same rules generate database objects and validate a proposed row. SQLite enforces the final write, including changes made outside the ORM.

## Create and inspect a table

```blood
let products = Model { table: "product", fields: [
    Field { name: "name", kind: .Text },
    Field { name: "color", kind: .Text, nullable: true },
    Field { name: "price", kind: .Integer },
    Field { name: "discounted_price", kind: .Integer, nullable: true },
] }
let offer = Q.expression("price", .Gt, F.field("discounted_price"))
let uncolored = Q.compare("color", .IsNull, "1")
let schema = products.constraints([
    DbConstraint.check("positive_price", Q.compare("price", .Gt, "0")),
    DbConstraint.check("valid_offer", offer),
    DbConstraint.unique("name_and_color", ["name", "color"]),
    DbConstraint.expression("uncolored_lower_name",
        DbExpr.field("name").apply(.Lower), .Some(uncolored)),
])
schema.create(mut db)?
let installed = schema.installed_names(mut db)?
```

An offer can omit its discounted price. SQL CHECK accepts an unknown result when a comparison contains NULL. Use a required field or an explicit null condition to reject it.

`schema.check()?` reports unknown fields and joins as `models.E012` and `models.E041`. Pass named many-to-many links, for example `schema.check([("tags", tags)])?`, to identify invalid references with `models.E013`. The primary key is available as `id` or `pk`. For a foreign key named `owner` the checks recognize `owner_id` too. These are local field checks, without Django's model registry or inheritance system.

`schema.create_sql()?` performs additional configuration, type and identifier checks and returns the creation statements in execution order. SQLite cannot bind parameters inside schema definitions. The compiler emits quoted schema literals from typed values. It rejects NUL in text and unsupported scalar operations. `schema.create` executes all statements atomically. `installed_names` verifies the declared SQL against the live SQLite catalog before returning the names. It does not discover unrelated constraints.

## Validate a proposed change

```blood
let candidate = ConstraintRow.new([
    ("name", "Tea"), ("price", "8"), ("discounted_price", "12"),
])
let violations = schema.validate(mut db, candidate)?
assert violations[0].name == "valid_offer"
```

Each violation has a `name`, `message` and `code`. Customize `violation_error_message` and `violation_error_code` on a rule. The message can use `%(name)s`. Names can use `%(app_label)s` and `%(class)s`, resolved against the schema's `app_label` and `class_name`. For ordinary field uniqueness errors, set `schema.verbose_name` to control the model label.

- On a new candidate, omitted fields use their declared default or NULL. `candidate.set_null("color")` supplies an explicit NULL.
- `ConstraintRow.new([("price", "6")], .Some(id))` loads the existing row and replaces only the supplied fields for validation. A uniqueness check ignores the row being edited.
- `schema.validate(mut db, candidate, ["color"])?` skips constraints that reference the excluded field, including dependencies of generated columns. This is useful for partial forms. Database checks are still enforced.
- `rule.validate(mut db, products, candidate)?` checks a single rule against an ordinary model, even if the rule has not been installed. For generated columns use the containing schema.

Validation reads the database and never writes a row. It does not run field validators, guarantee required values or reserve a unique key against other writers. Handle `bsqlite.Error.Constraint` at write time.

## Keys and generated columns

Plain unique rules create named indexes. Pass an optional `Q` condition to restrict uniqueness to matching rows. For multiple functional keys use `DbConstraint { name: "pair", expressions: [constraint_term(a), constraint_term(b, true)] }` where `a` and `b` are `DbExpr` values. The second key is descending. A `ConstraintTerm` can specify `when: .Some(condition)` for a CASE expression that returns NULL outside the branch.

SQLite normally permits multiple NULLs. Set `rule.nulls_distinct = false` to compare NULLs as equal. Each key gets a null indicator and a value using a fallback, keeping actual zero separate from NULL. The pinned `bsqlite` writer does not support direct expression indexes. Functional keys and null indicators use internal virtual columns named `__briar_constraint_N` and ordinary unique indexes. They appear in raw table metadata. The public model omits these implementation columns.

For a reusable calculated field add `GeneratedColumn { name: "discount", kind: .Integer, expression: DbExpr.field("price").pair(.Subtract, DbExpr.field("discounted_price")), stored: true }` to `schema.generated`. Use `schema.shape()?.objects()` to read it. Use the original `products` model for writes. Generated columns support deterministic text or integer expressions over ordinary columns and can be stored or virtual. Supported operations include case conversion, trimming, substring, length, integer arithmetic, coalescing, absolute value and square root. SQLite's case conversion is limited for non-ASCII text.

## Apply and reverse a change

```blood
let updated = schema.clone()
updated.rules.push(DbConstraint.check("price_cap", Q.compare("price", .Lte, "500")))
let plan = schema.changes(updated)?
schema.replace(mut db, updated)?
updated.replace(mut db, schema)?
```

`changes` previews the SQL. Use `replace` to execute it with the catalog, transaction and foreign-key checks. The old and new schemas must describe the same physical base model. The operation rejects stale table and managed-index definitions. Plain index changes use an atomic transaction or a savepoint. Check and generated-column changes rebuild the table and require a connection outside a transaction. The rebuild copies base columns and primary keys, preserves the autoincrement sequence, recreates declared indexes and checks foreign keys before commit. Unmanaged indexes or triggers block a rebuild. A violation while copying existing rows rolls back the operation. Reversing a change can also fail if newer data violates the earlier rules.

This API is independent of the model migration snapshot and graph formats. Keep both versions of the constraint schema in project code. Generic model rebuilds do not know these extra checks and generated columns. Deferrable uniqueness, INCLUDE columns, operator classes, composite primary keys and PostgreSQL DDL are outside this module.

Native tests map 65 Django 5.2.20 cases in `constraints.tests` and `invalid_models_tests.test_models`. One related validation test omits the Python child-model assertion. Additional tests exercise reversible changes, failure rollback, child records, sequence preservation and explicit NULL handling.

