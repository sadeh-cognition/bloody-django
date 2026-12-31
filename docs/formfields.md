# Field validation and formsets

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

## Scope and verification

Numeric lower and upper bounds and step comparisons use floating point, even when the decimal digits themselves are preserved. Avoid those comparisons for exact financial calculations. Input and exponent expansion are bounded. Localization uses explicit field options. The fields do not implement every Django widget, locale, Python callable, date format, or file type.

Run `blood test --frozen --engine native form*_tests.blood` from `framework/`. The [generator](../compatibility/port_forms.py) runs selected Django 5.2.20 methods and records each input, expected result, field limit, validation error and normalized widget assertion as a [static Blood test](../framework/forms_django_tests.blood). The [manual tests](../framework/formset_django_tests.blood) cover formsets and additional field cases. Names starting with `related` identify partial adaptations, such as a callable source of choices reduced to its returned choices.

To reproduce the generated tests in Linux, use the verified source checkout containing both `django/` and `tests/`. Run from the repository root.

```sh
uv run --project compatibility --frozen python compatibility/port_forms.py \
  "$HOME/.cache/briar/django-source/django-5.2.20" > /tmp/fields.blood
diff -u framework/forms_django_tests.blood /tmp/fields.blood
```
