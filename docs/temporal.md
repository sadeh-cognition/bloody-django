# SQLite date and time expressions

Use `temporal_field` to describe an existing [model](database.md) column and its logical type. These functions expect SQLite TEXT columns. Store dates as `YYYY-MM-DD`, times as `HH:MM:SS` and UTC timestamps as `YYYY-MM-DDTHH:MM:SSZ`. Times and timestamps can include fractional seconds before the final `Z`. Validate and normalize inputs on write. Ordinary SQL ordering and comparisons are lexical, so keep the same precision across a timestamp column, especially when comparing values within one second.

## Annotating and filtering

The example uses a tenant-scoped queryset and an integer `tenant_id`. It finds records from the 2025 ISO year, including any late December 2024 dates in its first week.

```blood
let start = temporal_field("starts_at")
let scoped = events.objects()
scoped.filter("tenant_id", .Eq, "17")
scoped.where_q(start.year_lookup(2025, .Eq, true)?)
let query = scoped.temporal([
    ("week", start.extract("week")?),
    ("monday", start.trunc("week", .Some(.Date))?),
])
query.filter(Q.compare("week", .Lte, "4"))
query.order_by("monday")
let rows = query.select(mut db, ["id", "week", "monday"])?
```

`year_lookup(year, op, iso)` builds a bound range against a UTC timestamp or date column. The default compares calendar years for equality. It supports `.Eq`, `.Gt`, `.Gte`, `.Lt` and `.Lte` for years 1 through 9998. Use a derived year instead when comparing expressions or working in another time zone.

- `temporal_field(name)` defaults to `.DateTime`. Use `temporal_field(name, .Date)` or `temporal_field(name, .Time)` for date-only or time-only values.
- `extract` returns integers for `year`, `iso_year`, `quarter`, `month`, `week`, `day`, `week_day`, `iso_week_day`, `hour`, `minute` and `second`. Weeks follow ISO 8601. Sunday is 1 for `week_day` and Monday is 1 for `iso_week_day`.
- `trunc` accepts `year`, `quarter`, `month`, `week`, `day`, `hour`, `minute` and `second`. Weeks start on Monday. It retains the source type unless you request a compatible result with `.Some(.Date)` or `.Some(.Time)`. The special `date` and `time` casts return just that component. `time` preserves fractional seconds and `second` drops them.
- `annotate(alias, expr)` adds another calculated field. Expressions refer to model columns. Use `filter(Q.expression("end_year", .Gt, F.field("start_year")))` to compare annotations or `filter_value(expr, .Eq, "3")` for a single unnamed expression.
- `select` preserves typed SQLite values including NULL. `values` returns text rows with NULL represented by the empty string. `count` counts matching model IDs with the queryset slice applied. `statement` returns SQL and bound parameters. The original predicates constrain the inner query. Derived predicates, ordering, distinct projections and slices apply outside it.

## Time zones

`query.use_offset(345)?` shifts timestamp inputs by 5 hours 45 minutes before computing components. `start.extract("hour")?.at_offset(0)?` explicitly selects UTC even when the query has a different default. Accepted offsets run from -1439 through 1439 minutes. Fixed offsets have no daylight saving rules.

For named regions use `zoned_values` with the framework's TZif reader. This example asks for local business hours and the start of the local year. The year's first day may have a different UTC offset from the timestamp.

```blood
let melbourne = zoneinfo("Australia/Melbourne")?
let results = scoped.zoned_values(mut db, [
    start.extract("hour")?.regional()?,
    start.trunc("year")?.regional()?,
    start.extract("hour")?.regional(.Some(TimeZone.utc()))?,
], melbourne)?
```

The query reads only the referenced timestamp columns in a single scoped SELECT. Blood projects each row after database filtering, ordering and slicing. The default region is UTC. Each explicit region overrides that default. Local date and time casts return civil components. Local timestamp truncation resolves the offset again at the bucket boundary, choosing the first occurrence of a repeated local time. Region projections require TZif files for named zones, preserve up to six fractional digits in a time cast, and return text with empty strings for NULL. They reject distinct queries. Region projections cannot appear in SQL predicates, ordering or writes.

## Current time and writes

```blood
let draft = articles.objects()
draft.filter("id", .Eq, "29")
draft.filter("published", .IsNull, "1")
let changed = draft.update_temporal(mut db, "published", TemporalExpr.now())?
```

`TemporalExpr.now()` uses the statement clock in UTC with millisecond precision. Pass a signed seconds delta such as `TemporalExpr.now(172800)` for two days later. The temporal execution methods refresh the SQLite connection's clock from `std.sys.Clock`. Callers executing `statement` manually must refresh it themselves. `update_temporal` writes one compatible column and returns the affected row count. Non-UTC datetime projections, sliced writes, distinct writes and primary key updates are rejected.

## Coverage and limits

Tests map 48 Django 5.2.20 methods in `db_functions.datetime`. A related test covers indexable exact year lookups. Its expression case generates two extraction calls because the outer filter can reuse the inner annotation. Django's SQL-shape test requires three. Native tests also exercise scoped offset conversion, invalid metadata and alias conflicts. The implementation is SQLite-specific. It does not provide native duration extraction, correlated temporal subqueries, automatic model date-type inference or a full Django expression tree.

