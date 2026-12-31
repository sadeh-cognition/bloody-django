# SQLite JSON expressions

Use `DbJson` to build JSON objects or arrays in SQL, query existing documents, and update selected keys without a read and rewrite in application code. The API extends [QuerySet](database.md). It uses the SQLite functions built into `bsqlite`.

## Storing documents

```blood
let events = Model { table: "events", fields: [
    Field { name: "tenant", kind: .Integer },
    Field { name: "payload", kind: .Text, nullable: true },
] }
events.create_json(mut db, ["payload"])?
let id = events.insert(mut db, [
    ("tenant", "42"),
    ("payload", "{\"tags\":[\"new\"],\"score\":12}"),
])?
```

`Model.create_json` creates a table with a `JSON_VALID` check for each named text column. SQLite rejects malformed documents even on direct writes. Omit a nullable column for SQL NULL, or store `"null"` for a JSON null. `Model.json_create_sql` returns the guarded DDL for inspection. The model still describes a text column. Automatic migration snapshots do not record these extra checks. Preserve the checks explicitly in any table rebuild.

## Querying a scoped set

```blood
let scoped = events.objects()
scoped.filter("tenant", .Eq, "42")
let payload = DbJson.column("payload")
let query = scoped.json([
    ("first_tag", payload.key("tags").index(0)),
    ("summary", DbJson.object([
        ("event", DbJson.field("id")),
        ("score", payload.key("score")),
    ])),
])
query.filter(payload.has_key("score"))
query.filter(payload.key("score").compare(.Gte, DbJson.number(10)))
query.order_by(payload.key("score"), true)
let rows = query.values(mut db, ["id", "first_tag", "summary"])?
```

The result contains the event ID, the encoded JSON string `"new"`, and a JSON object with the numeric event ID and score.

- `DbJson.field` treats an ordinary model field as a scalar. `DbJson.column` expects a complete JSON document. `DbJson.scalar` embeds a [database function](db_functions.md) such as `DbExpr.field("name").apply(.Lower)`.
- `DbJson.array` and `DbJson.object` nest freely. Use `text`, `number`, `real`, `boolean` and `null` for scalar values or `DbJson.parse(encoded)?` for validated JSON. Object constructors reject duplicate keys.
- `DbJson.lookup("payload__tags__0")?` resolves a Django-style path. Use `.key("0")` for a literal numeric object key and `.index(0)` for an array index. Explicit keys can include punctuation and double underscores. Paths, labels and values use bound parameters.
- `annotate(name, expression)` adds a projected JSON field. Later expressions can reference it using `DbJson.column(name)`. Aliases cannot shadow columns or earlier annotations. `array_length()` and `as_integer()` return numeric JSON expressions. Integer conversion uses SQLite casts.
- `select` preserves SQLite cell types and SQL NULL. `values` returns text rows with encoded JSON, including quotes around JSON strings. `read(mut db, name)?` returns a vector of optional `std.json.Value` values. `decoded` collapses SQL NULL and JSON null to `std.json.Value.Null`.
- `count` counts matching IDs after slicing. `group_counts(mut db, name)?` groups a projected column, counts nonmissing entries, and orders by count then key. It requires an unsliced, non-distinct queryset. `statement` returns one SQL statement and its parameters.

## Filtering and nulls

| Predicate | Meaning |
| --- | --- |
| `payload.is_null()` | The source column is SQL NULL. |
| `payload.key("k").is_null()` | The source is SQL NULL or the key is absent. |
| `payload.has_key("k")` | The key exists, including a key whose value is JSON null. |
| `payload.key("k").equals(DbJson.null())` | The key exists with the JSON value null. |
| `payload.has_keys(names)` or `payload.has_any_keys(names)` | All or any of the specified keys are present. |
| `payload.key("k").one_of(options)` | The value equals one of the JSON expressions. |

Combine predicates with `and_q`, `or_q` and `negate`. `exclude` preserves SQL's unknown result for missing keys inside non-null documents. Explicitly include `.is_null()` in an OR expression to include missing paths. Text lookups use `match_text` with exact, substring, prefix or suffix comparisons and their case-insensitive variants. Case folding follows SQLite's `LOWER`. String equality compares decoded text. Object and array equality compares compact JSON, including member order. Use consistent numeric precision and encoding on write. Structural containment and regular expression lookups are unavailable.

`DbJson.related("parent_id", parent, "payload")` reads a foreign-key target's document through its primary key. The special link `"id"` allows a correlated read of the same table. `outer.matching_json(mut db, "id", inner, ["id"])?` filters an outer queryset by IDs selected by the inner JSON query. Both querysets retain their own filters. A foreign key to the inner table can replace `"id"`.

## Writing changes

```blood
let pending = scoped.json()
pending.filter(payload.has_key("score"))
let revision = payload.set("approved", DbJson.boolean(true)).remove("obsolete")
let changed = pending.update(mut db, "payload", revision)?
```

`update` executes one SQL statement and returns the affected row count. The expression can use existing row values. `set_index` and `append` update arrays. SQLite leaves an incompatible container unchanged and does not create an object from a SQL NULL. Writes reject annotated, sliced and distinct queries. Custom encoders, PostgreSQL JSON operators, and automatic JSON model metadata are outside this module.

The native tests map 87 Django 5.2.20 methods across `db_functions.json` and `model_fields.test_jsonfield`. Additional tests cover scoped changes, typed nested array updates, escaped Unicode strings, alias validation and rejected writes.

