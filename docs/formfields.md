# Field validation and formsets

See [field validators and error messages](validation.md), [input formats and composite fields](composite-fields.md) for multi-part data and [Form widgets](widgets.md) for individual controls and fieldset rendering. See [Formsets and bulk editing](formsets.md) for management forms, cross-row validation and database-backed updates.

Use [FormField](../framework/forms.blood) to declare a field. `validate` returns a typed `Result<FormValue, str>`. The error contains the validation message. `validate_optional(.None)` represents an absent key.

```blood
let rating = briar.FormField {
    name: "rating", kind: .Decimal,
    numeric: briar.NumericOptions {
        minimum: "0", maximum: "5", step: "0.5",
        max_digits: 2, decimal_places: .Some(1),
    },
}
assert rating.validate("3.5") == .Ok(.Decimal("3.5"))
assert rating.validate("6").is_err()

let form = briar.Form.new()
form.add(move rating)
form.add(briar.FormField {
    name: "languages", kind: .MultipleSelect,
    choices: [("fr","French"),("en","English")],
})
form.bind([("rating","3.5"),("languages","en"),("languages","fr")])
assert form.is_valid()
assert form.cleaned_list("languages") == ["en","fr"]
```

For HTML, use `field.widget(raw)`, `field.render(raw, error)` or `form.render()`. Forms bind declared names only, ignore submitted changes to disabled fields, and retain every selected value for a multiple-select widget. Scalar fields use the last submitted value. Before persisting data, check `form.is_valid()`. The lower-level `field.clean(raw)` returns normalized text and does not by itself establish validity.

## Field options

| Kind | Behavior |
| --- | --- |
| `.Boolean`, `.NullBoolean` | Checkbox and three-state select. Unknown nullable values clean to `.Null`. |
| `.Integer` | Signed decimal digit text, optional integer bounds and step. Model forms enforce signed 64-bit limits. |
| `.Decimal`, `.Float` | Use `NumericOptions`. Decimal scale is validated before insignificant zeros are removed. Set `localized: true` and supply decimal and grouping separators to parse local input. |
| `.Select`, `.MultipleSelect` | Use key and label pairs. Set `coerce` to `.Integer`, `.Float` or `.Boolean` for typed choice validation. Boolean coercion follows Python string truthiness. Call `validate_many(values)` directly for a list. |
| `.Slug`, `.Regex` | Slugs default to ASCII. Enable `allow_unicode` for Unicode letters and numbers. `FormField.regex(name, pattern)` preserves whitespace by default. Patterns use Blood's regex package. |
| `.Uuid`, `.IpAddress` | Canonical UUIDs and IP literals. Restrict `protocol` to `.V4` or `.V6`, or use `.Both` with `unpack_ipv4` for mapped addresses. |
| `.Email`, `.Url` | Email has a default 320-character limit. URLs default to HTTP for missing schemes. Set `assume_scheme: "https"` to prefer HTTPS. URL fields may accept external hosts, so use a separate policy for redirects. |

`validate_combo(fields, raw, required)` passes each normalized scalar value to the next field. `has_changed` compares normalized values. Multiple selections use `changed_many` and ignore order. A bound formset exposes `has_changed()`, `row_changed(index)` and `cleaned_data()`. The latter preserves blank extras as empty rows. Use `cleaned_rows()` to skip blank and deleted rows before saving.

## Temporal values

The independent [ISO helpers](../framework/utils_dateparse.blood) accept calendar dates, clocks and combined datetimes. `parse_date`, `parse_time` and `parse_datetime` return `.None` for unrecognized syntax and fail with `TemporalError.Invalid` for out-of-range civil values. The datetime helper preserves a numeric offset in minutes, including the distinction between UTC and an unspecified zone. A standalone time discards the offset. Fractions are truncated to microseconds. These helpers implement a bounded subset of ISO input and do not resolve regional time zones.

Date, time and datetime fields accept typed initial values with `validate_value` and compare them with submitted strings using `changed_value`. The [temporal parser](../framework/forms_temporal.blood) checks leap years, calendar limits, and clock ranges. Set `input_formats` for custom formats. Supported directives are `%Y %y %m %b %B %d %H %I %M %S %f %p %z`. English month names and US numerical dates are the defaults. Datetimes also recognize ISO dates and timestamps even when custom formats are set. A `FormMoment` keeps a civil date, clock and optional fixed UTC offset in minutes. Named time zones and daylight saving transitions require separate handling.

```blood
let when = briar.FormField {
    name: "appointment", kind: .DateTime,
    input_formats: ["%d/%m/%Y %I:%M %p"],
}
assert when.clean("25/10/2006 2:30 PM") == "2006-10-25 14:30:00"
assert when.validate("2023-02-29").is_err()
```

A `.Duration` field uses [FormDuration](../framework/forms_duration.blood), storing a signed day count and a nonnegative microsecond remainder within that day. Use `duration.format()` for the Django representation or `duration.format(true)` for ISO. The parser accepts day and clock strings, plain seconds, Python timedelta text, PostgreSQL day-time intervals and the day/time subset of ISO 8601. Components are bounded to 14 integer digits, fractional components are truncated at six places and the parser rejects input longer than 256 bytes.

## Structured data, validators and files

- A [JSON field](../framework/forms_json.blood) uses `kind: .Json` and returns `.Json(std.json.Value)` or `.Null`. Passing an already decoded value to `validate_value` avoids a second parse. Object order is ignored for changes. Number spelling remains significant. Default rendering uses a textarea, preserves malformed input and escapes HTML. Set `display: .Text` for a single-line input.
- Scalar `validators` are functions of type `fn(str) -> Option<str>`. They receive nonempty normalized values after built-in checks. Return `.None` on success or `.Some(message)` for the first error. Use `coerce_choice` or `coerce_choices` for a typed conversion after checking choice membership.
- [FileField](../framework/forms_files.blood) accepts the framework's parsed multipart data. Use `field.bind(data, initial_key)` with a trusted existing storage key. Handle `.Empty`, `.Existing(key)`, `.Upload(file)` and `.Cleared` separately. For multiple uploads call `field.validate_many(data.files)`, which filters by field name and validates all matches before returning a list. Set upload limits at the multipart parser. Extension checks use filename metadata and cannot establish the actual file type. Validation never writes or deletes files.
- Set `display: .Hidden` or `.Radio` to change presentation independently of the cleaner. Radio widgets use the field's choice pairs. Hidden inputs are still untrusted submitted data.

## Scope and verification

Numeric lower and upper bounds and step comparisons use floating point, even when the decimal digits themselves are preserved. Avoid those comparisons for exact financial calculations. Input and exponent expansion are bounded. Localization uses explicit field options. The fields do not implement every Django widget, locale, Python callable, date format, or file type.

Run `blood test --frozen --engine native form*_tests.blood` from `framework/`. The [generator](../compatibility/port_forms.py) runs selected Django 5.2.20 methods and records each input, expected result, field limit, validation error and normalized widget assertion as a [static Blood test](../framework/forms_django_tests.blood). Manual tests cover [formsets](../framework/formset_django_tests.blood), [JSON](../framework/forms_json_tests.blood), [uploads](../framework/forms_files_tests.blood) and [additional fields](../framework/forms_extra_tests.blood). The generator also exercises Django duration utility methods and round trips. Names starting with `related` identify partial adaptations, such as a compiled Python regex reduced to its pattern. See [field choices](form-choices.md) for native typed inputs, providers and filesystem choices.

To reproduce the generated tests in Linux, use the verified source checkout containing both `django/` and `tests/`. Run from the repository root.

```sh
uv run --project compatibility --frozen python compatibility/port_forms.py \
  "$HOME/.cache/briar/django-source/django-5.2.20" > /tmp/fields.blood
diff -u framework/forms_django_tests.blood /tmp/fields.blood
```

## URL length

Use `FormField { name: "site", kind: .Url, url_validator: UrlValidator { max_length: 4096 } }` to accept URLs up to 4,096 characters. The validator defaults to 2,048 characters and still checks the scheme, host and whitespace. The field’s own `max_length` is an independent constraint on the normalized value. Increasing the field limit alone leaves the validator limit unchanged.
