# PostgreSQL bulk creation

Inside a PostgreSQL `sql.Db` scope, use `Model.pg_bulk_create()` with the same `BulkRow` values used by the SQLite ORM. For an existing model with integer fields named `root` and `square`, insert two rows with one statement.

```blood
let created = squares.pg_bulk_create([
    BulkRow.new([("root", "2"), ("square", "4")]),
    BulkRow.new([("root", "3"), ("square", "9")]),
])?
let first_id = created[0].key.id
```

For structs deriving `DBRecord`, use `pg_bulk_create_records<MyRecord>(records)?`. Both APIs return `PgCreatedRow` values from PostgreSQL's `RETURNING` clause. Each row has a table and ID in `key`, nullable text representations of the model fields in `values`, and foreign keys available through `row.related("reporter")`. This lookup returns the related table and ID without another query.

## How PostgreSQL receives the batch

* Two or more rows with the same supplied fields use `UNNEST` with one bound array per column. Fields can be supplied in different orders. SQL nulls and text such as `"NULL"` are distinct.
* A single row, an expression, `.Now`, or a mix of supplied and omitted fields uses one `VALUES` statement. Missing fields take database defaults. An empty batch sends no query.
* The optional second argument specifies physical scalar types for existing schemas. For example, use `articles.pg_bulk_create(rows, [("pub_date", .Date)])?` for a date column represented by a text model field. Length-limited text uses a `varchar[]` cast so the destination column enforces its own limit. The adapter rejects unsaved relationships and duplicate or unknown field names before executing SQL.

The operation uses PostgreSQL statement atomicity. It does not split batches, update conflicting rows, or support array-valued columns. The `VALUES` path must fit the driver's bind limit. For large inputs, choose batches that fit memory and wrap them in a transaction when all batches must succeed together. Results follow PostgreSQL's returned row order. Supplying explicit IDs leaves sequence management to the caller.
