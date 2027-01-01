# PostgreSQL JSON field queries

`postgres/pg_jsonfield.blood` adds typed `jsonb` expressions to the
optional PostgreSQL adapter. The caller supplies `sql.Db`. No PostgreSQL
extension is needed.

Register each existing JSON column by name on the model. The adapter
uses the name for identifier validation. A `.Text` descriptor works with
these methods when the physical column is `jsonb`. The generic schema
builder still creates text columns for `.Text`. Provision the database
column separately.

```blood
pub fn published_articles(articles: QuerySet) -> Vec<i64>
    needs { sql.Db } fails { sql.Error, DbJsonError } {
    let details = PgJson.field("metadata")
    let wanted = PgJson.parse("{\"published\": true}")?
    articles.pg_json_ids(details.contains(wanted))?
}
```

- `Model.pg_insert_json(column, value)` inserts a document and returns
  its integer primary key. Other columns must allow defaults.
  `.None` writes SQL NULL. Wrap a parsed JSON null in `.Some` to store
  the JSON value `null`.
- `PgJson.field()`, `literal()` and `parse()` construct the two sides
  of `contains`, `contained_by` and `equals`. Both sides can use `key`
  and `index`. PostgreSQL handles containment, including its distinct
  rules for arrays, nested objects and scalars. A string containment
  test does not perform substring matching.
- `PgJson.lookup("metadata__tags__0")` selects the first array item.
  Use `.key("0")` for a literal numeric object key. Keys, indices and
  documents are bound parameters. Array indices are signed 32-bit
  offsets and negative values count from the end.
- `QuerySet.pg_json_ids(predicate)` returns matching IDs in primary key
  order. `pg_json_exists` stops after one match. Both methods operate
  on the source query's selected rows, after any slicing.
- `QuerySet.pg_json_distinct(expr)` uses PostgreSQL `DISTINCT ON` on
  the JSON values. SQL NULL sorts last. Results retain the distinction
  between a missing path (`.None`) and a JSON null (`.Some`).

Seven native tests cover the PostgreSQL-only containment and deep
distinct behavior in Django 5.2.20's `model_fields.test_jsonfield`.
Each database test creates a temporary relation within a transaction.
One separate regression covers binding order, punctuation in object keys,
array offsets, and SQL versus JSON nulls. The Django test asserting an
interpolated SQL log line remains unclaimed. The adapter binds those
parameters without rendering them into a log.
