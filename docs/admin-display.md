# Admin display and lookup utilities

Use `AdminCellFormat` to build list and read-only views. The formatter accepts the same `FormValue`, `FormField` and `LocaleFormats` types used by Briar forms.

```blood
let fmt = AdminCellFormat { locale: LocaleFormats.new("en", true), empty: "—" }
let website = FormField { name: "website", kind: .Url }
let cell = fmt.display_for_field(.Text(address), website)?
let markup = cell.html()
```

The result is an `HtmlValue`. Use `.html()` at an HTML boundary. `.value()` returns the raw text or markup. URL rendering uses Briar's standard URL validator independently of custom field validators and escapes both the link and its caption. Pass `avoid_link` to force plain text. A null choice can have its own label. Boolean fields use the admin icon path under `static_url`. JSON fields preserve Unicode and object order. For foreign mappings that have tuple keys, `display_mapping` supports a plain-text fallback for string entries.

`BoundField.admin_label_tag(false)` adds the inline class and handles required and checkbox labels. Supply trusted markup only through `mark_safe`. Ordinary labels are escaped automatically.

## Metadata and filtering

Create an `AdminFieldResolver` from an `AdminSystemModel`. Supply `AdminFieldSpec` entries for verbose labels and help text, model labels for reverse one-to-one names, and descriptions for callable fields. `label_for_field` returns the label and an optional attribute that identifies the resolved field or callback. `lookup_field` reads an already authorized `AdminDisplayRecord`. Its typed values take precedence over string columns. Populate `related` with preloaded records keyed by relation path. These lookups never fetch missing rows.

`model.admin_lookup_q(parameters)?` returns a reusable ORM predicate. It combines repeated values with OR and different keys with AND. Use `AdminLookupValue.Items` for `__in` lists and `.Text` for individual comparisons. Direct model fields and foreign keys followed by `__pk` are supported. An unsupported lookup fails before query execution. Apply your own allowed filter list and row scope before evaluating user-selected parameters.

Django's Python callables and properties are represented by explicit Blood functions. The existing admin HTTP handlers remain unchanged. The two utility test files cover the 22 selected executable methods from Django 5.2.20's `admin_utils.tests.UtilsTests`.
