# PostgreSQL range widgets and fixtures

The [optional adapter](../postgres/) builds on [PostgreSQL ranges](postgres-ranges.md). Its controls render a pair of endpoints without depending on the SQLite application renderer.

## Render and bind a range

```blood
priv fn appointment() fails { PgRangeValidationError } {
    let field = PgRangeField.new("appointment", .DateTime)
    let widget = field.formfield().widget(.SplitDateTime)
    let html = widget.as_form("appointment")
    assert html.contains("appointment_0_0")
    let data = [
        ("appointment_0_0","01/01/2026"), ("appointment_0_1","09:00"),
        ("appointment_1_0","01/01/2026"), ("appointment_1_1","11:30"),
    ]
    let interval = widget.clean("appointment",data)?
    assert interval == .Some(PgRangeValue.between("2026-01-01 09:00:00","2026-01-01 11:30:00"))
}
```

By default, `form.widget()` uses two inputs named `name_0` and `name_1`. The split layout adds a second suffix for date and time. Either endpoint may be absent. A supplied split endpoint requires both components. The same range validator checks ordering and required values.

- `widget.render(name, .Range(interval))` renders only the inputs. You can also pass `.Null`, `.Blank`, or `.Pair(start,end)`.
- `widget.as_form(name)` renders a fieldset with a generated legend. Use `widget.as_form(name,true,data)` for a bound table row. Names and values are escaped.
- `form.widget(.Paired,true)` enables hidden initial inputs. `widget.has_changed(name,data)` then compares the submitted `initial-` controls to the current pair after conversion. For ordinary controls, supply the original value as the third argument.
- `form.prepare_value(interval,"Africa/Johannesburg")?` uses the active PostgreSQL service to convert each aware RFC 3339 timestamp to a local wall time. It returns two optional strings. Unbounded endpoints remain absent. A naive date/time stays local. The conversion uses the server's time-zone data and binds both the zone and instant as parameters. Use this explicitly before rendering aware values.

This API handles individual fields. It does not generate a complete HTML form, a CSRF token or validation error markup. The controls use the range form's existing calendar input formats.

## Bind field metadata and choices

`field.bind("schedule.shift",choices)` sets the model label and field name on both the range and its scalar base field. `PgRangeChoice` carries a value, a label, an optional group and a tuple flag. Its value has type `PgRangeValue`. Use `bound.check()` for field-name and binding consistency, and `bound.get_field_display(value,false)` for an integer list. The default fallback uses tuple notation. The typed choice structure enforces pair shape at compile time. Model labels are explicit strings.

## Exchange Django JSON fixtures

```blood
priv fn export_days() fails { PgRangeValidationError } {
    let field = PgRangeField.new("days", .Integer)
    let row = PgRangeFixture { model: "bookings.stay", pk: .Some(42) }
    row.set(field,.Some(PgRangeValue { upper: .Some("10") }))?
    let json = PgRangeFixture.dump([row])
    let restored = PgRangeFixture.load(json)?
    assert restored[0].value(field)? == .Some(PgRangeValue { upper: .Some("10") })
}
```

Use one `set` call per field, including SQL nulls. The outer JSON stores a null or a JSON string containing the range. Empty intervals use the separate empty flag. Unbounded endpoints are inner nulls. Brackets survive a round trip, including nondefault bounds. Integer, decimal, date and timestamp endpoints are converted using their base type. Reading a UTC timestamp ending in `Z` normalizes the suffix to `+00:00`.

Fixtures support a nullable integer primary key and range fields. The default input limit is 1 MiB. `load` reads the envelope, and `value` validates the inner payload against the supplied field. Neither operation persists anything. For storing intervals use `PgRangeQuery.insert`.

## Verification

The [extra tests](../postgres/pg_range_extra_tests.blood) adapt 13 methods from Django 5.2.20's `postgres_tests.test_ranges` and add independent regressions for escaping, partial split inputs and invalid fixtures. They use the pinned upstream JSON fixture. Run the adapter with `python3 postgres/test_pg.py --version 16 --upstream` and repeat with version 17.
