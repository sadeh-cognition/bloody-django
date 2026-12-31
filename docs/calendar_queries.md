# Ordering and calendar queries

Use a [SQLite queryset](database.md) to find the first or last row, or to list the days, months and other periods containing matching records. Store dates as `YYYY-MM-DD` text and timestamps in a consistent UTC ISO 8601 format. Ordering a text column compares its stored strings. Normalize offsets and fractional precision before saving if chronological comparisons matter.

## Ordering and extrema

```blood
let query = article.objects()
query.filter("published", .IsNull, "0")
let recent = query.ordered(["-published", "id"])?
let first = recent.first(mut db)?
let last = recent.last(mut db)?
let oldest = query.earliest(mut db, ["published", "id"])?
let news = query.calendar(["published", "id"])
let newest = news.latest(mut db)?
```

* `ordered(fields)` returns a copy with replacement ordering. `order_by` appends to the current query. A leading minus sign requests descending order. `pk` refers to `id`. `reverse()` inverts explicit ordering on a copy.
* `first` and `last` return an option. On an unordered model query they use the primary key. `earliest` and `latest` replace any existing ordering and raise `MatchError.NotFound` on empty results. Pass tie breakers when the field is nonunique.
* `calendar(latest_by, date_only)` stores local defaults on a snapshot. Specify fields on `earliest` or `latest` to override the defaults. Missing ordering fields and requests to reorder a sliced query raise `CalendarError.Invalid`. SQLite sorts NULL before non-null values in ascending order. Filter them out if needed.

## Distinct periods

```blood
let months = query.dates("published", "month", "DESC")?
let total = months.count(mut db)?
let first_page = months.values(mut db, .Some(12), 0)?
let local_hours = query.datetimes("published", "hour", "ASC", 330)?.values(mut db)?
```

`dates` accepts `year`, `month`, `week` or `day`. `datetimes` also accepts `hour`, `minute` and `second`. Weeks start on Monday. Both methods return a deferred `DateSeries`. `values` runs a single ordered SQL query and returns a vector of ISO date strings or RFC 3339 timestamp strings. `count` counts distinct bucket starts. Existing filters apply before truncation, and SQL NULL or unparseable dates are omitted. Use `ASC` or `DESC` for ordering. Supply limit and offset to `values` for paging. Rows are materialized per call. Streaming iteration is unavailable.

Timestamps default to UTC. The final optional argument is an offset in minutes east of UTC, applied before truncation. It represents a fixed offset without daylight saving transitions. SQLite date functions have millisecond precision. For date-only columns, pass their paths in `calendar([], ["published_on"])`. This prevents accidental time conversion or shifting of those dates. The underlying text metadata alone cannot identify a date-only field.

## Follow one relationship

```blood
let dates = article.objects().calendar()
dates.children("comments", comment, "article_id")?
dates.many("categories", article_categories)?
let activity = dates.dates("comments__posted_at", "week")?.values(mut db)?
let replies = comment.objects().calendar()
replies.parent("article", article, "article_id")?
let years = replies.dates("article__published", "year")?.values(mut db)?
```

The relation aliases are local to the calendar. Register foreign keys in either direction or use a `ManyToMany` relation, reversing it first if needed. Traversal supports one hop. The SQL compiler validates identifiers against models and binds the base queryset filters. These APIs target SQLite. See [ordering tests](../framework/db_calendar_order_tests.blood) and [date series tests](../framework/db_calendar_series_tests.blood).

