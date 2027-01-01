# Accent-insensitive lookups on PostgreSQL

Briar's PostgreSQL adapter supports Django-style `unaccent` comparisons on `.Text` fields stored as PostgreSQL `varchar` or `text`. Install the PostgreSQL `unaccent` extension in the application database before using these operations. The runtime assumes the extension's functions are on the connection's search path. It leaves extension management to the database administrator.

## Literal and field comparisons

Inside an active `sql.Db` provider, start with a queryset for a model with `name` and `alias` text columns.

```blood
let customers = customer_model.objects()
let exact = customers.pg_unaccent("name",.Eq,"André")?
let prefix = customers.pg_unaccent("name",.IStartsWith,"andrÉ")?
let aliases = customers.pg_unaccent_field("name",.IExact,"alias")?
```

The first query matches both `André` and `Andre`. It keeps case significant. The second matches names beginning with either spelling in any case. The third compares two columns on each selected row. Each terminal operation performs one SQL statement and returns `Vec<PgUnaccentHit>` in ascending ID order. A hit includes `id`, the original `text` and the unaccented `normalized` value with its original case.

Both sides use PostgreSQL's unaccent dictionary. Results depend on that dictionary and database collation. The input queryset's filters, distinctness, ordering and slice determine the candidate rows before the accent-insensitive comparison. A null operand never matches, including for `.Ne`. Use the regular queryset `.IsNull` filter for null checks.

| Comparison | Lookups |
| --- | --- |
| Equality | `.Eq`, `.Ne`, `.IExact` |
| Literal substring | `.Contains`, `.IContains` |
| Literal prefix | `.StartsWith`, `.IStartsWith` |
| Literal suffix | `.EndsWith`, `.IEndsWith` |
| Lexical order | `.Lt`, `.Lte`, `.Gt`, `.Gte` |

For SQL inspection use `customers.pg_unaccent_statement("name",.EndsWith,.Value("ré"))?`, or supply `.Field("alias")` as the final argument. The compiler validates columns against the model and binds literal inputs independently of the SQL text. Characters such as `%`, `_` and backslash have their literal meanings.

## Verification

The four named adaptations of Django 5.2.20's `postgres_tests.test_unaccent.UnaccentTest` run on both varchar and text, matching the inherited `UnaccentTextFieldTest` cases as well. The tests use temporary tables and pinned transactions on a disposable database. They install and remove the extension within each transaction only when it was initially absent. The conforming-strings case checks the effective setting, switches it off locally and restores its previous value. A separate native regression covers literal metacharacters, field comparisons, nulls, parameter order, distinct ordered slices and invalid inputs.
