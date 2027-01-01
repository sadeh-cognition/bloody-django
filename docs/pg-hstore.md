# PostgreSQL hstore

The optional adapter stores flat string maps in PostgreSQL's native
`hstore` and `hstore[]` columns. An application must provision the hstore
extension and its columns before calling these APIs. The application code
does not install extensions. Keep the extension in a trusted schema on
the connection's search path.

## Model binding and queries

Register the column name on an existing `Model` as a text field so that
the query compiler can validate identifiers. The physical column must
have the matching hstore type. The generic schema builder still maps
`.Text` to SQL text, so create these columns separately. Supply the
PostgreSQL adapter's `sql.Db` capability to the caller.

```blood
pub fn label_document(model: Model, id: i64) -> Vec<HStoreRow>
    needs { sql.Db } fails { sql.Error } {
    let labels = HStore.new([("state", .Some("review")), ("owner", .None)])
    let _ = model.pg_patch_hstore(id, "labels", labels, ["obsolete"])?
    let query = model.objects()
    query.filter("id", .Eq, "$id")
    query.pg_hstore("labels", .HasKey("owner"), HStoreOptions {
        annotate_key: .Some("state"),
    })?
}
```

- `HStore.has(key)` checks whether a key exists. `get(key)` returns
  `.None` for both a missing key and a null value. `same(other)` compares
  maps independently of their entry order.
- `Model.pg_insert_hstore` inserts one map or a null column and returns
  the new integer primary key. Other columns must accept defaults.
  `pg_update_hstore` replaces a map. `pg_patch_hstore` merges changes
  in one SQL statement, treating a null column as an empty map. Removal
  wins if a key also appears in the supplied changes.
- `Model.pg_insert_hstore_array` and `pg_hstore_array` support
  one-dimensional arrays of non-null maps. An empty array and a null
  column produce different results.
- `QuerySet.pg_hstore` applies a lookup to the rows selected by the
  source query, including any prior limit or offset. It returns IDs,
  nullable maps and an optional extracted value. Default order is by
  ID. Set `order_key` to sort on a value, with ID as the tie breaker.
- `HStoreLookup` covers equality, containment, membership, key sets,
  transformed key and value arrays, null tests, and text comparisons.
  `.CompareLiteralKey` extracts a key from a bound hstore literal.
  `HStoreOptions.scope` selects a direct test, an ID subquery, or a
  same-row correlated subquery. The adapter binds keys and values as
  parameters. Regex operators use PostgreSQL syntax. Set an appropriate
  statement timeout when processing user-defined patterns.

## Validation and fixtures

`HStoreField.clean` enforces string or null model values.
`HStore.coerce` converts supported scalar atoms to strings before saving.
`HStoreField.formfield()` builds a JSON form field with the model's
required flag and key validator. It preserves null values and converts
scalar numbers and booleans to text. Nested arrays and dictionaries are
rejected. Limit input sizes at the request boundary. `HStoreKeys`
supports required keys, strict extra-key rejection, custom messages,
and reconstruction from its migration options.

`HStoreFixture.dump` and `load` read and write Django-shaped JSON records
containing hstore fields, hstore arrays and nullable integer primary keys.
The loader defaults to a 1 MiB input limit. It does not apply the records
to the database or resolve other field types.

## Verification scope

The native tests correspond to 54 methods in Django 5.2.20's
`postgres_tests.test_hstore`. Three extra regressions cover bound punctuation,
wildcards, fixture validation and update behavior. Django's rendered SQL
log assertion remains outside this count because the adapter uses bound
parameters and does not render those values in a SQL log.

Run these tests only through the disposable PostgreSQL test harness.
Each database case uses a private transaction and a temporary table. A
transaction-scoped advisory lock serializes extension setup. Rollback
discards the test schema, temporary table and any newly installed
extension. An existing public hstore extension remains in place.
