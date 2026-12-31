# Time zones, date formatting and numbers

These are direct Blood APIs in the `briar` namespace. Related guides cover [HTML and text](utilities.md) and [template rendering](templates.md).

## Convert an instant for a request

```blood
provide { std.sys.SystemFs } {
    let paris = zoneinfo("Europe/Paris")?
    let utc = TimeZone.utc().from_unix(0)?
    let there = localtime(utc,paris)?
    assert format_datetime(there,"Y-m-d H:i:s O")? == "1970-01-01 01:00:00 +0100"

    let request = ZoneContext.new(TimeZone.utc())
    let local = request.override(.Some(paris))
    assert local.localdate(utc)? == std.time.date(1970,1,1)?
    assert request.current().name() == "UTC"
}
```

`ZoneContext.django_default()` loads the `America/Chicago` zone. For a different project default, pass a zone to `ZoneContext.new`. Each request owns its active zone. `activate` and `deactivate` change the scope. `override` returns a separate scope, `override(.None)` selects the default, and `with_zone` runs a pure string callback in a child scope. No method changes the process time zone.

`now()` and `today()` require `std.sys.Clock`. Set `freeze(timestamp)` to replay an instant in tests. With `use_tz` enabled, `now()` returns an aware UTC datetime. With it disabled the result is naive in the default zone. `today()` requires an aware clock.

`ZonedDateTime.naive(civil)` holds a `std.time.DateTime` without an offset. Use `make_aware` to attach a zone, `localtime` to convert an aware value and `make_naive` to convert it and drop the offset. Use `same_instant` when two zones might represent the same instant. Ordinary equality compares the local representation and zone data as well.

### Daylight saving and zone data

For a repeated wall time, pass `true` as the second argument to `ZonedDateTime.naive(civil,true)` to select the later occurrence. During a forward jump, that same flag selects the offset after the change. To reject either kind of wall time, check `zone.ambiguous_or_missing(civil)?` before attaching the zone. `TimeZone.from_unix(seconds,nano)` reconstructs the fold flag from an instant.

`zoneinfo(key)` reads canonical IANA names from `/usr/share/zoneinfo` using `std.sys.Fs`. Install the system `tzdata` package for the named-zone tests. Supply a trusted alternate directory as the second argument or load packaged bytes directly with `TimeZone.from_tzif(name,bytes)`. Empty components, absolute paths and dot segments are rejected. The last component must be a regular file. Use canonical names because aliases may be symlinks. Load zones once at startup if you use them frequently.

The reader accepts TZif versions 1 through 4 with POSIX timestamps, up to 1 MiB per file, 32,768 transitions and 256 offset types. Post-table DST rules use month, week and weekday syntax such as `M3.2.0`. Leap-second tables and Julian-day recurrence syntax are unsupported. Future results depend on the rules in the installed database. Civil conversions cover years 1 through 9999. The clock's nanosecond timestamp has a smaller range. Fixed offsets, including `TimeZone.utc()` and `get_fixed_timezone(345)?` for UTC+05:45, need no filesystem access.

## Display dates and intervals

`format_date(date,pattern)`, `format_time(time,pattern)` and `format_datetime(value,pattern)` accept Django's single-letter markers. Escape a literal marker with a backslash. Date-only inputs reject time-of-day markers. For an explicit default zone, pass it as the third argument to `format_date` or `format_datetime`. The fallback is UTC. The functions take an optional fourth language argument. English names are the default and French long names are available. RFC 5322 always uses English.

```blood
let start = std.time.date(2021,1,1)?
assert format_date(start,"o-W")? == "2020-53"
let instant = TimeZone.utc().from_unix(0)?
assert format_datetime(instant,"c")? == "1970-01-01T00:00:00+00:00"
assert format_datetime(instant,"r")? == "Thu, 01 Jan 1970 00:00:00 +0000"
```

`scope.timesince(value)` and `scope.timeuntil(value)` compare against the clock. Supply `.Some(reference)` as the second argument for an explicit comparison. The reference is converted to the input's zone before comparing wall times. Crossing a daylight-saving boundary can therefore differ from subtracting Unix seconds. Mixing aware and naive values fails.

For two civil datetimes in one zone, use `timesince(start,now)` or `timeuntil(end,now)`. Both accept a depth, language and optional `IntervalStrings`. The latter pairs a translation `Catalog` with `IntervalLabel` records for year, month, week, day, hour or minute. Each label contains singular and plural patterns with a `%(num)d` placeholder and an optional translation context. Translation happens when the count is known, including zero minutes. This uses the catalog's one/other plural policies.

## Display numbers

```blood
let options = NumberFormat {
    decimal_sep: ",", decimal_pos: .Some(2),
    grouping: 3, thousand_sep: ".", force_grouping: true,
}
assert format_number(.Decimal("-1234567.899"),options)? == "-1.234.567,89"
assert format_number(.Decimal("1e9999"),options)? == "1,00e+9999"
```

Choose `.Integer` for signed 64-bit values, `.BigInteger` for longer digit strings, `.Decimal` for exact decimal and exponent input, `.Float` for finite binary floats and `.Text` for existing numeric text with significant leading zeros. `.CustomDecimal` accepts decimal text and a pure formatting function for display conventions such as a currency prefix. The return value is plain text. Escape it if it enters HTML.

Decimal positions truncate toward zero and pad with zeros. Omitting `decimal_pos` preserves decimal scale. Enable grouping with `force_grouping` or with both `use_l10n` and `use_thousand_separator`. For nonuniform grouping, `groups: [3,2,0]` consumes three digits from the right followed by repeating groups of two.

Decimal values with over 200 combined significant digits and absolute exponent use scientific notation. Decimal input and requested precision are limited to 65,536 bytes and places respectively. Separators may be up to 128 bytes and the grouped integer part up to 1 MiB. Invalid decimal syntax and excessive sizes return `NumberFormatError`.

## Verification

Run the following inside `framework` with the system zone database installed.

```sh
blood check --frozen --all-errors
blood lint --frozen
blood test --frozen --engine native utils_*.blood
blood test --frozen --engine native --asan utils_*.blood
```

The native tests preserve the source labels of Django 5.2.20's `utils_tests.test_dateformat`, `test_timezone` and `test_numberformat` suites and the additional `test_timesince` methods. Callback-scoped overrides and custom numeric formatters stand in for Python decorators and subclass hooks. Extra checks cover malformed TZif files, DST rules beyond 2038, mixed-width grouping, precision bounds, and translation contexts.
