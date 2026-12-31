# Localized dates, numbers and forms

Choose one `LocaleFormats` per request. The language can come from the request's negotiated locale. The second argument turns on thousands separators.

```blood
let de = LocaleFormats.new("de-at",true)
let total = FormValue.Decimal("12345.60")
assert de.localize(total)? == "12.345,60"
let source = "{% load l10n %}{{ total }} ({{ total|unlocalize }})"
assert de.render(source,[("total",total)])? == "12.345,60 (12345.60)"
```

`localize(value)` formats a typed scalar. Its optional second argument accepts a date pattern or a named format like `SHORT_DATE_FORMAT`. `localize_input(value)` instead uses the locale's preferred input format. `get_formats(name)` returns all accepted patterns. `set_default(name,values)` changes project defaults and `set(name,values)` overrides this particular profile. For reusable settings, pass `LocaleModule` records and an ordered list of module paths to the constructor. Earlier paths win. Regional settings take precedence over their parent language within each path. `for_language(code)` keeps the project defaults and configured modules.

## Forms

```blood
let de = LocaleFormats.new("de",true)
let spec = FormPresentation.new("Order")
spec.add(de.field(FormField { name: "items", kind: .Integer }))
let form = de.present(spec,QueryDict.from_pairs([("items","1.234")]))?
assert form.is_valid()
assert form.cleaned_data()?.lookup("items") == .Some(.Integer("1234"))
let context = Context.new()
de.bind_form(mut context,"order",form)?
let html = de.render("{{ order.items }}",[],context)?
```

`field` marks the control as localized and sets its numeric separators or temporal input formats. Use the same profile to bind requests with `present`. It normalizes localized numeric input before validation. `display(form)` produces a presentation copy and preserves failed submissions. `bind_form` exposes the rendered controls including `as_text` and `as_hidden`. `select_date(years)` builds localized select controls with translated month names.

## Template scope

`LocaleFormats.render` supports nested `{% localize on %}` and `{% localize off %}` sections, plus `localize`, `unlocalize`, `date`, `time` and `floatformat` as the first filter on an explicitly supplied scalar. Use `{% load l10n %}` before the localization tags and filters. Supply a local `FormMoment` as the fourth argument to resolve `{% now "DATE_FORMAT" %}` in this locale. The renderer puts results into the normal template context, so automatic HTML escaping still applies.

This is an opt-in pass over the supplied template source. It doesn't traverse includes, track loop or alias shadowing, or infer scalar types from arbitrary context values. Keep localized bindings distinct from names rebound in the template. Use literal filter arguments. Patterns for form parsing are limited to the native field parser's directives. This API formats civil times and does not infer a time zone. For natural-day comparisons, `Context.set_reference_zone` and `Context.set_local_instant` resolve each timestamp's offset separately with a `TimeZone`.

## Regenerating the data

The checked-in Blood table covers Django 5.2.20's 106 language metadata entries. It includes localized month and weekday names, public format settings and the default admin language list. See [Django's license](../compatibility/LICENSE.Django). The runtime reads this table without a Python dependency.

```sh
cd compatibility
uv run --locked python locale_data.py --check
```

Omit `--check` to write a new table from the pinned Django distribution. To run the native tests, run `blood test --frozen --engine native locale*tests.blood humanize*tests.blood` in `framework`.
