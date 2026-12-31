# Model lookups

## Boolean expressions

Start with a filtered queryset. Use `summaries()` to build an immutable SQL query over its result, preserving filters, bound parameters and slices.

```blood
let seasons = season.objects().summaries()?
let year = DbExpr.field("year")
let recent = year.compare_int(.Gte, 2000)
let subset = seasons.mark("recent", recent)?.matching(DbCondition.flag("recent"))?
let rows = subset.project(["year", "recent"])?.order_by(["year"])?.select(mut db)?
```

`compare` accepts typed expressions on either side. Numeric comparisons accept both integer and real operands. `is_null` tests for SQL nulls. `in_values` drops literal nulls and returns a false predicate for an empty list. `between` includes both endpoints. Compose conditions with `and_also`, `or_else`, `xor` and `negate`. Use `equals` to compare two boolean results, including the output of a correlated `mark_exists` or `lookup` subquery. Wrap a regular `Q` with `DbCondition.where_q`.

- `mark` projects a boolean. SQLite returns integer zero, integer one, or SQL null. A projected value can be used in ordering, filtering, grouping and aggregate expressions.
- `matching` applies the predicate directly to the query. `match_alias` selects a named `ConditionAlias` without projecting it. Matching false requires a false result. Negation follows Briar's `exclude` convention and also accepts null results.
- `choose` projects a conditional expression with two compatible typed branches. For example, `seasons.choose("era", recent, DbExpr.text("current"), DbExpr.text("older"))?`.
- Dynamic patterns such as `name.compare(.Contains, substring)` escape literal percent signs, underscores and the escape character in the right-hand expression using SQL. SQLite's default LIKE rules apply. Case-insensitive matching is limited by SQLite's text functions.

## Lookup paths

Build joins once with `SummaryQuery.join` and supply a parent path for nested joins. Each path resolves against the available projection. The longest matching field name wins, including joined fields called `gt` or `year`. Filtering on two columns from the same join uses the same related row.

```blood
let games = game.objects().summaries()?.join(season_relation)?
let paths = games.paths()
let modern = paths.filter("season__year__gte", .Integer(2000))?
let team = modern.paths().filter("home__startswith", .Text("New"))?
let result = team.select(mut db)?
```

`LookupInput` accepts literals, expressions and lists of expressions. Use `.Boolean` for `isnull` and `.List` for `range` or `in`. Registered unary transforms, such as `paths.transform("slug", "length", .Length)?`, apply only to that path registry. `paths.declare("published", .DateTime)?` enables year, month, day, hour, minute and second extraction using SQLite's UTC calendar functions. Date-only and time-only hints expose only meaningful components. `.EmptyAsNull` treats an empty exact-match input as null for models that normalize empty data on write. Build dynamic paths from fields an application is allowed to expose. This interface has no automatic joins or implicit permissions.

## Keyed reads and navigation

```blood
let q = article.objects()
let selected = q.keyed(mut db, "slug", .Some(["first", "second"]))?
let first = selected.get("first")
let all = q.keyed(mut db)?
```

`keyed` accepts the primary key, a declared unique field, or a column backed by an unconditional single-column unique index. It rejects sliced queries and composite or partial indexes as evidence of uniqueness. Keys use their stored string representation. SQL null has its own `null_row` slot. If distinct rows would overwrite one another, including multiple nulls, the read fails. An omitted key list means all matching rows. An empty list skips the data query.

The default batch size is limited by a 999-parameter budget, including the original query's parameters. `queries` counts data fetches only. Inferring uniqueness from a live table can require additional catalog queries. Wrap a multi-batch read in a transaction if all batches require the same snapshot. `adjacent(mut db, anchor, "pub_date")` seeks the next matching row using the primary key to break ties. Pass `true` as the last argument to reverse direction. Supply an anchor from the same model with a non-null pivot value.

For comparisons to other querysets use `lookup_query` with `.In` or `.Exact`. Exact matches require an explicit one-row limit. Both variants require one selected column and default to `id`. For a single-column aggregate projection use `SummaryQuery.match_first`. Supply a deterministic ordering before selecting from multiple rows.

## Streaming

```blood
let cursor = q.members("id", [.Some("1"), .None, .Some("5")])?.iterator()?
let ids: Vec<i64> = []
let delivered = cursor.each(mut db, mut ids, |mut out: Vec<i64>, move row: FetchedRow| -> Result<bool, bsqlite.Error> {
    out.push(row.id)
    .Ok(true)
})?
```

`iterator()` compiles the SQL without touching the database. Each cursor runs at most once and exposes the bound statement and execution count. The callback owns each `FetchedRow`. Return `.Ok(false)` to stop early or `.Err(error)` to abort. `collect` reads the remaining stream into memory. A provably empty membership test skips execution. Use `get` on a row to distinguish null from an empty string. The API targets SQLite. Only `lookup_query` additionally records the PostgreSQL rendering through the existing subquery machinery.

