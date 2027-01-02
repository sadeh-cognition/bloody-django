# PostgreSQL array columns

The optional [PostgreSQL adapter](../postgres/) exposes `PgArrayField`, `PgArrayExpr` and `PgArrayQuery` in the `briar` namespace. Their operations use the current `sql.Db` service. They work with existing PostgreSQL tables or with tables created using `PgArrayField.ddl()`. Run the following in a fresh database under `sql.pg.Pooled(pool)`.

```blood
priv fn array_example() needs { sql.Db } fails { sql.Error } {
    let labels = PgArrayField { name: "labels", kind: .Varchar }.ddl()?
    let _ = sql.exec("CREATE TABLE articles(id serial PRIMARY KEY, $labels)", [])?
    let articles = PgArrayQuery { table: "articles" }
    let id = articles.insert([("labels", PgArrayExpr.strings(["guide","postgres"]))])?

    let field = PgArrayExpr.column("labels")?
    let guides = articles.filter(field.compare(.Contains, PgArrayExpr.strings(["guide"])))
    assert guides.ids()? == [id]
    assert guides.values<Vec<str>>(field)? == [["guide","postgres"]]

    // Write the first label back as a one-element array in the database.
    assert guides.update("labels", field.take(0)?)? == 1
    assert guides.values<str>(field.at([0])?)? == ["guide"]
}
```

## Choosing expressions

- Use `integers` for integer arrays and `strings` with an optional element type for text, timestamps, UUIDs, IP addresses, JSON and ranges. PostgreSQL casts the bound parameters. Use `mapped` with an application function for enums and custom element types.
- `PgArrayExpr.null()` encodes SQL NULL. `PgArrayExpr.array(.Integer, [PgArrayExpr.null()])` encodes an array with one null element. `PgArrayExpr.integers([])` encodes an empty array. `length()` preserves SQL NULL, returns zero for an empty array and measures the first dimension of a nonempty array.
- `at([0,1])` selects a scalar from the first row and second column. `slice(1, .Some(3))` selects the second and third elements. `slice(2)` runs from the third element to the end. `take(2)` keeps only the third element in an array. This zero-based convention assumes PostgreSQL arrays with the standard lower bound of 1.
- `PgArrayExpr.rectangle(axes)` selects a multidimensional range. For a matrix, `field.rectangle([.Index(1)])?` keeps the second row, while `field.rectangle([.Index(1),.Index(2)])?` returns a one-by-one matrix. `field.rectangle([.Range(1,.None),.Range(1,.Some(3))])?` selects from the second row onward and includes the second and third columns. Each `PgArrayAxis` uses zero-based offsets. A range excludes its end. Index selection preserves rank for nonempty results. Omitted trailing axes retain all values.
- Supply one to six axes. Starts and indices must be below 2,147,483,647. An explicit stop must be at least its start and no greater than 2,147,483,647. Equal bounds produce an empty array. Bounds refer to arrays with the usual PostgreSQL lower bound of 1. This API checks integer bounds before dispatch and preserves the source expression's bind order. Use `at([1,2])` to return a scalar. The typed axis API leaves string transform parsing unchanged.
- `transform("0__1")`, `transform("0_2")` and `transform("len")` accept the respective lookup suffixes. Predicates include equality, ordering, containment, overlap, null checks, membership and case-insensitive substring matching on the PostgreSQL array text.
- A query can project scalar and array expressions, filter rows, order by an element, group by projection positions and apply HAVING. `inner.array(field)` constructs an array from a one-column SELECT. To correlate it with the outer query, supply distinct aliases and qualify outer columns with `PgArrayExpr.column(name, alias)`. The [native tests](../postgres/pg_array_tests.blood) show subqueries, grouped lookups and array updates.
- `rows` returns JSON text for each projected value. `values<T>` decodes one column into typed Blood values. Use `Option<Vec<Option<i64>>>` for an integer array where both the column and its elements are nullable. JSON null and SQL NULL both decode as JSON null. Preserve exact decimal precision using a text cast where appropriate.

## Boundaries

The adapter assumes an integer `id` key for inserts and `ids()`. Table and column names are quoted single identifiers, with a separate optional alias. Values are bound parameters. Filtering and ordering return new queries. An unfiltered update applies to every row. Use a transaction for multi-statement changes.

The API composes PostgreSQL expressions separately from the SQLite model and migration layer. The database enforces rectangular array shapes and casts. PostgreSQL accepts declared array sizes as type information without enforcing a maximum length. Enforce application limits separately. Negative offsets, custom lower bounds, arbitrary raw SQL expressions, automatic Python model metadata and Python tuple conversions are outside this API.

## Verification

Run the disposable PostgreSQL test suite with a local `postgres:16` or `postgres:17` Docker image. Add `--upstream` to replay the pinned Django methods as well.

```sh
python3 postgres/test_pg.py --version 16 --upstream
python3 postgres/test_pg.py --version 17 --upstream
```

Each native test opens its own pool and creates session-local temporary tables. The adapter tests use the published loopback test URL supplied by the runner.
