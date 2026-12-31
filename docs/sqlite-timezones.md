# SQLite datetimes and time zone aware forms

Use `SQLiteDateTimes` to adapt Django-style datetime text in SQLite. An application controls three different time zones.

| Setting | Purpose |
| --- | --- |
| `scope.default_zone()` | Interprets naive datetime inputs at the database boundary and converts aware values compared with a date field. |
| `scope.current()` | Interprets local form inputs, displays initial values, and selects calendar days and hours for queries. |
| `connection` | The wall clock used in a stored text column. It defaults to UTC. |

Keep a separate scope per request. Load IANA names with `zoneinfo` from a system with TZif files or supply a fixed offset. The examples below assume the surrounding function has the required capabilities and propagates errors.

## Storing an instant

```blood
let scope = ZoneContext.new(zoneinfo("Africa/Nairobi")?)
scope.activate(.Some(zoneinfo("Europe/Paris")?))?
let codec = SQLiteDateTimes { scope }
let events = Model {
    table: "events",
    fields: [Field { name: "starts", kind: .Text }],
}
events.create(mut db)?
let instant = ZonedDateTime.parse("2011-09-01T13:20:30+03:00")?
let raw = codec.value(instant,"Event.starts")?
let id = events.insert(mut db,[("starts",raw.clone())])?
```

Here SQLite stores `2011-09-01 10:20:30`. `codec.read(raw)?` returns an aware value in the connection zone. Compare aware values with `same_instant` across different offsets. `codec.values(mut db, events.objects(), "starts")?` returns one optional value per result and keeps SQL NULL distinct from empty text.

The wire format is `YYYY-MM-DD HH:MM:SS` with six fractional digits when microseconds are nonzero. Keep the format and the connection zone uniform within each column. Other APIs that expect UTC text ending in `Z` have a different storage convention. For direct cursor parameters in this format, `sqlite_cursor_datetime` takes a naive value already in the connection zone. `sqlite_cursor_time` refuses an offset because a time of day alone has no date.

With timezone support enabled, `value` and `midnight` append diagnostics for naive values to `codec.warnings`, then interpret them in the default zone. Inspect these messages at the operation boundary. A date field compared to a datetime uses `codec.day(instant)?`. Use `codec.stamps("updated","created")?` for automatic timestamps on insert and `codec.stamps("updated")?` on edits. Set `scope.use_tz = false` for legacy naive storage. In that mode the adapter rejects aware datetimes and calendar operations use the stored local clock.

## Queries

```blood
let query = events.objects()
query.filter("starts",.Gte,codec.value(instant,"Event.starts")?)
let month = codec.filter_part(mut db,query,"starts","month","9")?
let count = month.count(mut db)?
let days = codec.datetimes(mut db,query,"starts","day")?
```

Use bound values from `codec.value` for comparisons, membership, ranges and raw SQL. Min/max work on canonical text. Decode the non-null results with `codec.read`. The `filter_part` helper supports `date` and extraction names such as `iso_week_day`. Use unpadded integers for numeric comparisons. `datetimes` returns distinct calendar boundaries in local order, with offsets recomputed at each boundary. An optional final `true` reverses the order.

Named-zone projection reads a scoped snapshot into memory. `filter_part` rejects prior slices and returns the original query restricted to the matching primary keys. Use small scopes within the SQLite parameter limit, and use one transaction if a concurrent writer could change the data. Use ordinary indexed comparisons for large ranges.

Local text without an offset cannot preserve both instances of a repeated hour. Keep `connection` at UTC for instants. For elapsed-time arithmetic, an alternative is an integer column with `instant.unix_micros()?`, `TimeZone.utc().from_micros(value)?` and `QuerySet.arithmetic` using `.DateTime`. The tests show a database-side two-hour update. Use microsecond precision for both representations.

## Validating a form

```blood
let form = Form.new()
form.add(FormField { name: "starts", kind: .DateTime })
let cleaned = form.bind_zoned([("starts","2011-10-30 02:30:00")],codec.scope)?
if form.has_error("starts","ambiguous_timezone") {
    assert !form.error_list("starts").is_empty()
}
```

Here the active zone is Paris. The posted time occurs twice as clocks move back. Zone-aware validation rejects ambiguous times and gaps. Supply an explicit numeric offset to disambiguate. Successful typed values are in the returned map, keyed by field name. Check `form.is_valid()` before saving. For `starts_0` and `starts_1` inputs, pass `["starts"]` as the final argument to `bind_zoned`. Configure split names only for datetime controls. Legacy mode leaves naive form values unchanged.

For a `ModelForm`, explicitly set the text column's input kind to `.DateTime`. The zoned binder converts validated values to connection text before model validation and uniqueness checks. The usual model-form save path still applies.

```blood
let options = ModelFormOptions { fields: .All, kinds: [("starts",.DateTime)] }
let editor = ModelForm.new(events,options)?
editor.bind_zoned(mut db,[("starts","2011-10-30T02:30:00+02:00")],codec)?
if editor.is_valid() {
    let _ = editor.save(mut db)?
}
```

Call `initial_zoned(scope, [("starts", instant)])?` on either form type before rendering. For existing database rows, call `ModelForm.edit_zoned(mut db, events.objects(), id, options, codec)?`. This converts the stored values for display and retains the original row snapshot for stale-write protection. Disabled datetime controls on an existing row retain the original stored instant even if its display time repeats. Custom model clean hooks receive normalized database text. The ordinary bind methods keep their existing behavior.

## Verification

Run the two test files together inside `framework`.

```sh
blood test --frozen --engine native sqlite_datetimes_tests.blood zoned_forms_tests.blood
```

The 52 Django 5.2.20 ports come from `timezones.tests` in `LegacyDatabaseTests`, `NewDatabaseTests`, `LegacyFormsTests` and `NewFormsTests`. Seven tests requiring database-native timezone support are outside the SQLite subset. The ports use request-local warning lists in place of Python's process warning hooks. Additional native tests cover repeated hours, invalid split input, uniqueness after timezone conversion, scoped edits, disabled fields, sliced queries and negative Unix microseconds.
