# Input formats and composite form fields

Use [InputFormats](../framework/forms_formats.blood) to pair a date or time parser with the [widget](widgets.md) that displays its result. Settings are ordinary Blood values, so requests with different languages can coexist.

```blood
let formats = briar.InputFormats { times: ["%I:%M %p", "%H:%M"] }
let definition = briar.FormField { name: "start", kind: .Time }
if formats.bind(definition) is .Some(bound) {
    if bound.field.validate("17:30") is .Ok(value) {
        assert bound.widget.format_value(value) == .Some("05:30 PM")
    }
}
```

The first site format is the display default. A field's explicit `input_formats` replaces its accepted formats independently of the display default. Datetimes retain their existing ISO parsing path. `InputFormats.for_language` offers selected German and Dutch formats and otherwise leaves the normal field defaults in place. The widget formatter supports numeric civil dates and times, including `%I` and `%p` for twelve-hour clocks. There is no global locale mutation or time-zone conversion.

## Split dates and times

`SplitDateTimeField { name: "start" }` combines controls named `start_0` and `start_1`. Pass a QueryDict to `bind` or a pair of typed or textual values in `FormValue.Many` to `validate`. A successful result is a naive `FormValue.DateTime` or, for a completely blank optional field, `FormValue.Null`. The two components can have separate accepted formats. The field checks both parts and returns a vector of errors. Customize messages by supplying pairs keyed by `required`, `invalid`, `invalid_date` or `invalid_time`. A disabled field uses trusted initial data supplied by the application.

## Combining other controls

[MultiWidget](../framework/forms_multi.blood) renders a vector of controls. It appends numeric suffixes by default. Supply `suffixes` to name components, using an empty string for a component that keeps the parent name. Repeated values are preserved by multiple-choice controls. An optional `decompress` callback converts a stored string to control values.

`MultiValueField` pairs those controls with an equally sized vector of `FieldPart.Scalar` or `FieldPart.Split` definitions. It supports required and optional components, disabled binding, comparison against initial values, structured error collection and an optional `compress` callback. The callback receives validated components. The caller must implement reversible conversion for the application's own data format and handle malformed stored data. A trusted initial value should come from the application model. File uploads still need `FileField` validation on the request's separate file collection. This implementation supports nested split datetimes and does not provide arbitrary recursive composite fields.

The [composite test fixture](../framework/forms_multi_tests.blood) combines text, repeated choices and two date/time inputs. It demonstrates browser binding, value compression, rendering, disabled inputs and change detection.

## Tests

```sh
cd framework
blood test --frozen --engine native forms_input_formats_tests.blood forms_multi_tests.blood
```

[The format generator](../compatibility/port_input_formats.py) replays each original clean and format call, and feeds the actual Blood parse result back to its widget. Django 5.2.20 exposes three custom format test classes through function wrappers. Its standard runner cannot load their individual method labels. The generator exercises those 12 underlying methods with translation disabled and marks them as partial adaptations.
