# Form presentation

Use these optional `briar` APIs alongside [form validation](templates.md). Keep script URLs, CSS sources, field definitions and attribute names under application control.

## Declare static dependencies

```blood
let calendar = FormMedia.new([("all",["calendar.css"])],["core.js","calendar.js"])
let search = FormMedia.new([],["core.js","search.js"])
let profile = Form.new()
profile.add(FormField { name: "birthday", kind: .Date })
profile.add(FormField { name: "city" })
let media = profile.media([
    ("birthday",Widget { kind: .Date }.with_media(calendar)),
    ("city",Widget {}.with_media(search)),
])
let ctx = Context.new()
ctx.static_url = "/assets/"
ctx.set_media("form.media",media)
let head = render_template("{{ form.media.css }}",ctx)?
let scripts = render_template("{{ form.media.js }}",ctx)?
```

`FormMedia.plus` combines declarations without changing either input. It preserves dependency lists until rendering, so a later declaration can order two previously independent assets. `resolve()` computes a stable topological order for scripts and each CSS medium. Cycles return first-seen order and a diagnostic in `warnings`. CSS media names sort alphabetically when rendered. Styles precede scripts in `media.render()`. `only(.Js)` and `only(.Css)` take resolved subsets.

Use `MediaDefinition`, `MediaGroup` and `MediaAsset.script` or `MediaAsset.css` for attributes such as integrity, async and media. Paths starting with `/`, `http://` or `https://` are preserved. Other paths are URL-encoded and joined to the static prefix. HTML attributes are escaped. `MediaAsset.trusted_html` deliberately bypasses escaping. Reserve it for application-generated markup. Combining matching paths retains the first asset's attributes, so put integrity-bearing declarations first. `MediaWidget.derive` inherits all, CSS, JS or no parent declarations depending on `MediaInclude`. A callback supplied with `dynamic` can use the current widget and inherited declarations.

## Bind split dates

```blood
let picker = SelectDateWidget.new(["2027","2028","2029"])
let form = Form.new()
form.add(FormField { name: "start", kind: .Date })
let post = QueryDict.parse("start_year=2028&start_month=2&start_day=29")
let bound = form.bind_dates(post,[("start",picker.clone())])?
assert bound.is_valid()
assert bound.cleaned("start") == "2028-02-29"
let raw = picker.value_from_data(post,"start") ?? ""
let html = picker.render_field(form.fields[0],.Text(raw.clone()))?
```

`starting(local_date)` offers ten years beginning with the supplied year. `current(scope)` obtains that date from a [zone context](utils.md). English, Dutch, German and French have built-in month labels and input formats. Use `input_format` for numeric strptime-style input, `date_format` for display order, and `months` to supply custom labels. `with_labels` takes year, month and day placeholders in that order. Form-bound required fields omit blank choices.

Invalid dates retain their individual selections for redisplay. The field checks calendar validity independently of the displayed year range. Missing component keys fall back to a single input such as the one produced by `as_hidden`. `has_changed` can compare a posted hidden initial when requested. Hidden values are supplied by the client and are unsuitable for authorization decisions.

## Render a bound field

```blood
let signup = Form.new()
signup.add(FormField { name: "username", max_length: 20, help_text: "Choose a public name." })
signup.bind([("username","")])
if signup.bound_field("username") is .Some(field) {
    let html = field.render()
    assert html.contains("aria-invalid=\"true\"")
    assert html.contains("aria-describedby=\"id_username_helptext id_username_error\"")
}
```

`Form.bound_field` snapshots the field, its current value, and its validation errors. Obtain a fresh snapshot after adding errors. The optional second argument is a `Widget`. Its default is a text box. Choose the appropriate control explicitly for passwords, choices, hidden inputs, and other special types. Supply a widget's choices when selecting a choice control.

`BoundField.render` supports `.Div`, `.List`, `.Paragraph` and `.Table` layouts for one field at a time. Div rendering associates grouped controls with a fieldset and legend. Hidden controls omit labels and descriptions. `auto_id` defaults to `id_%s`, and an empty string disables generated IDs. An explicit widget ID overrides the label target. An explicit `aria-describedby` overrides the generated association. Captions, errors and help text are escaped. A trusted `HtmlValue` can be supplied for a caption.

These are explicit Blood types and callbacks. They do not execute Python metaclasses, widget subclasses, Jinja templates, or static-file storage adapters. The compact `Form.render()` path remains available separately.

## Check the implementation

Run from `framework` with the locked dependencies.

```sh
blood test --frozen --engine native forms_media*.blood widgets_selectdate*.blood forms_bound*.blood
blood lint --frozen
```
