# Human-readable numbers and dates

Briar supports `{% load humanize %}` and the six filters from Django's humanize library. Use a request-local context to supply the language and clock. A render never reads the machine clock implicitly.

```blood
let ctx = Context.new()
ctx.localize(Catalog.new(), "en")
ctx.set_int("rank", 23)
ctx.set_int("visitors", 1250000)
let now = std.time.parse_rfc3339("2024-03-01T04:30:00Z")?
ctx.set_reference_time(now, -21600)?
ctx.set_instant("posted", std.time.parse_rfc3339("2024-02-29T23:30:00Z")?)

let source = "{% load humanize %}{{ rank|ordinal }} of {{ visitors|intcomma }} — {{ posted|naturalday }}"
assert render_template(source, ctx)? == "23rd of 1,250,000 — today"
```

| Filter | Example | Notes |
| --- | --- | --- |
| `ordinal` | `23rd` | Nonnegative integer strings. French uses trusted superscript markup for the generated suffix. Nonnumeric input still goes through normal HTML escaping. |
| `apnumber` | `seven` | Spells out integers one through nine in English, German or French. |
| `intcomma` | `1,250,000` | Groups digits even when plain numbers are ungrouped. German and French have localized separators. `intcomma:False` uses comma grouping. |
| `intword` | `1.3 million` | Names large integers up to the googol scale. Supports English and German units. |
| `naturalday` | `yesterday` | Formats distant dates with the regular date filter. Accepts an optional format such as `naturalday:"Y-m-d"`. |
| `naturaltime` | `an hour ago` | Represents seconds, minutes, hours and calendar intervals. Uses nonbreaking spaces between counts and units. |

The same functions are available directly in the `briar` namespace. Pass a decimal string to `ordinal`, `apnumber`, `intcomma` or `intword`. Pass two `std.time.Date` values to `naturalday`, or two `std.time.Timestamp` values to `naturaltime`. Direct return values are plain strings. Escape untrusted input before insertion into HTML.

Use `ctx.set_decimal(key, value)?` for fixed-point strings with a fractional part, or `ctx.set_float(key, value)` for binary floating point. `ctx.group_numbers(true)` enables locale-aware grouping of plain numeric variables. Strings with fractional parts use the text fallback of `intcomma`, so use a numeric setter when the locale must determine the decimal mark.

## Clock and locale boundaries

Supply `ctx.set_reference_time(now, offset_seconds)?` for relative template dates. The offset is local time minus UTC. For example, UTC minus six hours is `-21600`. The optional third argument disables local conversion when false. Without a reference clock, relative filters return the input unchanged. `ctx.set_instant` represents an absolute instant and `ctx.set_datetime` supplies a local wall time. Use instants for accurate intervals across offset changes.

This implementation uses a fixed UTC offset. It cannot infer historical daylight saving transitions from names such as `America/Chicago`. Date words and short relative phrases use English. Longer calendar intervals include Czech past and future inflections. Supported locales are built in. Other locales currently fall back to English.

## Verification

Run the following checks from the framework directory.

```sh
blood test --frozen humanize_django_tests.blood
blood test --frozen humanize_tests.blood
```

The [upstream ports](../framework/humanize_django_tests.blood) cover 14 Django 5.2.20 methods and one related fixed-offset adaptation for Chicago. The latter is excluded from exact method coverage. [Additional native tests](../framework/humanize_tests.blood) check escaping, grouping, clock offsets and calendar boundaries.
