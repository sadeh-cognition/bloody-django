# Database query tools

These helpers work with Briar's SQLite backend. The tests use Django 5.2.20's SQLite behavior, including the host-only address search in `string_lookup.tests`. That test's historical name mentions PostgreSQL. It does not exercise PostgreSQL's native `inet` type.

## Read one period at a time

```blood
let periods = articles.objects().datetimes("published", "day", "DESC")?
let stream = periods.iterator()
let first_three: Vec<str> = []
let seen = stream.each(mut db, mut first_three, |mut out: Vec<str>, move bucket: str| -> Result<bool, bsqlite.Error> {
    out.push(move bucket)
    .Ok(out.len() < 3)
})?
```

Constructing the iterator starts no query. Its first `each` call opens a single bound statement and reads one ISO bucket per callback. Returning `.Ok(false)` ends iteration. A second call yields no more results. Database and visitor errors close the statement. SQLite can still materialize the distinct set or sort internally.

For a CLI, `CalendarRequest.from_args(["published", "day", "DESC"], true)` checks positional arity at runtime. Pass the request to `query.calendar().periods(request)` to validate the field, truncation kind and direction. The ordinary `dates` and `datetimes` methods require a field and kind at compile time.

## Endpoint selection and decoding

Use `.summaries()?.group(["article"], [("likes", Metric.of(.Average, "likes_count"))])?.order_by(["-likes", "article"])?` and call `first(mut db)` or `last(mut db)` on the result. Both return an optional typed row in projection order. Use an explicit ordering after grouping or projecting away `id`. Ordering by multiple fields gives deterministic tie breaks.

For custom decoding, `QuerySet.slice_with(mut db, start, stop, step, decoder)` fetches a bounded interval and passes the typed row set to the decoder before applying the positive step. `first_with` and `last_with` fetch at most one row. The decoder must return one value per input row and handle empty inputs. Errors propagate even for an empty result. Apply these methods to an unsliced query.

## Relations and object predicates

`query.with_parents([author, publisher], ["author", "publisher"])?.fetch(mut db)?` resolves the foreign table names against the supplied model registry and joins requested parents in one statement. Read each parent through `result.one(result.rows[0], "author")` or `result.first` for optional links. Pass only models the application permits the caller to see. For row-level access restrictions, use explicit scoped `DbRelation` objects with the prefetch API instead.

`Q.model_object("author", author, display, .Some(id))?` keeps a display label for `repr()`. Call `resolve(article)?` to obtain a predicate checked against the declared foreign key. Unsaved references are display-only. Avoid logging sensitive display labels. `ip_host` validates a single IPv4 or IPv6 host before storing it in a text column.

## Conditional writes

For a dynamic builder, `When.from_inputs` combines a predicate or boolean literal with optional equality lookups. `Case.from_nodes` checks the resulting branch list. For SQLite tables with additional native storage types, `StorageCase` accepts bound `.Blob`, `.Real` and file-name `.Text` values. Use `query.update_storage_cases(mut db, [("binary", expr)])?` to update all matching rows in one statement. The target column must exist in the model and have a compatible declaration in SQLite. Reading through `select` preserves typed values. The model's general-purpose DDL and string lookups do not gain binary or floating-point field types. `file_reference` presents a null file name as an empty string. These operations only change database values.

## Commit diagnostics

Queue `CommitAction<T>` events with `db_with_hooks`. In its post-commit dispatcher call `action.dispatch(mut db, handle, report, true)?`. For immediate delivery outside a transaction, omit the last argument. Calling this method inside a manual transaction fails.

The handler reports an application failure with `.Err(CommitFailure { cause, detail })`. A robust action forwards that failure and its typed cause to the diagnostic sink and permits later callbacks to run. The caller supplies the sink. Runtime failures such as database and logging errors still propagate. A non-robust action stops delivery on the first failure. Delivery occurs after commit, so these failures do not roll back stored changes.

## SQLite catalog

`describe_table` exposes `ColumnInfo.field_type()` and `display_size()`. These infer SQLite field families and declared char widths, returning none for unknown declarations. SQLite's auto fields share an integer primary key and duration fields appear as big integers.

`describe_constraints(mut db, table)?` lists primary keys, column and explicit indexes, foreign keys and CHECK expressions. It preserves composite key order and exposes the original CHECK expression. SQLite lacks a CHECK catalog pragma, so column references are inferred by scanning the stored declaration. This scanner understands quoted identifiers, strings and comments. It does not perform general SQL name resolution. Treat inferred references as descriptive metadata, never as authorization to drop columns.

