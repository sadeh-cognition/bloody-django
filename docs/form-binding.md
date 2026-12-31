# Binding and rendering a form

`FormPresentation` connects typed field validation to widgets. Define it once, then call `present()` on each request. The resulting `PresentedForm` owns that request's fields, errors and cleaned values. A GET uses `present()?`. A POST uses `present(.Some(post))?`, even when the submitted dictionary is empty.

```blood
let registration = FormPresentation.new("Registration","signup")
registration.add(FormField { name: "email", kind: .Email })
registration.add(FormField { name: "language", kind: .Select,
    choices: [("en","English"),("de","Deutsch")] }, .Some(Widget { kind: .Radio }))

let empty = registration.present(.None,[("language",.Text("de"))])?
let markup = empty.render(.Div)
let post = QueryDict.from_pairs([("signup-email","user@example.com"),("signup-language","de")])
let submitted = registration.present(.Some(post.clone()))?
if submitted.is_valid() {
    let values = submitted.cleaned_data()?
    assert values.lookup("language") == .Some(.Text("de"))
}
```

`Form.presentation()` builds a definition from an existing form's declarations. Re-adding a field replaces it in place. `FormPresentation.inherit("Child",[parent.clone()])` copies declared fields and providers. The child's own settings control layout and validation. Set `order` to move fields forward while preserving the original order of any unlisted fields. Unknown keys are ignored.

## Request handling

- Initial values are display defaults. Disabled fields use their initial value when submitted. A provider passed to `add` is evaluated once per snapshot unless an explicit initial value overrides it.
- Repeated keys in `QueryDict` feed multiple-choice controls. Use `present_lists` when the data is already a `MultiValueDict<str>`. A split datetime consumes two inputs ending in `_0` and `_1`.
- For a file field, supply a `.File` or `.ClearableFile` widget and pass the upload slice as the third argument to `present`. `is_multipart()` indicates when the outer form needs multipart encoding. Validated files and clear requests are returned in `uploads` separately from scalar `cleaned_data`. The application remains responsible for storage.
- Check `is_valid()` before saving. An invalid submission can contain partially cleaned data. Reading cleaned data from an unbound form fails with `PresentationError.Unbound`. A form-wide `clean` callback returns messages displayed as non-field errors.
- `empty_permitted` skips validation of an unchanged submission. Set `use_required` to false for that mode.

## Delaying validation

Use `instance` to keep an unevaluated submission. Calling `repr()` lists field names and binding state without running validation. Call `is_valid()?`, `full_clean()?` or `snapshot()?` to evaluate it once. Subsequent reads share the same validated state. Reading `cleaned_data()?` before a bound submission has been evaluated fails with `PresentationError.Unbound`. Each returned snapshot is a copy.

```blood
let pending = registration.instance(.Some(post.clone()))
let before = pending.repr()
if pending.is_valid()? {
    let values = pending.cleaned_data()?
    assert values.lookup("language") == .Some(.Text("de"))
}
let snapshot = pending.snapshot()?
```

`pending.data()` and `pending.files()` return independent multi-value dictionaries. Passing an explicitly empty files dictionary also binds the instance. Use `initial_provider(key,callback)?` before evaluation for stateful defaults. The callback has signature `fn(mut Record) -> FormValue`. Its record belongs to the instance. Explicit initial values take priority over callbacks. To resolve a single default without caching it, use `registration.get_initial_for_field(key,initial)?`. Time and datetime controls discard subseconds by default. Override `supports_microseconds` on a field definition to choose the behavior for a custom control.

## Cleaning fields together

Register `clean_field` to inspect fields validated earlier in declaration order. The callback runs only after its own field passes validation. A returned error removes that field from cleaned data.

```blood
fn check_confirmation(form: PresentedForm, value: FormValue) -> Result<FormValue,HtmlValue> {
    let data = form.cleaned_data() ?? return .Ok(value.clone())
    if data.lookup("password") is .Some(first) && first != value {
        return .Err(HtmlValue { text: "The passwords do not match." })
    }
    .Ok(value.clone())
}
```

```blood
let spec = FormPresentation.new("Signup")
spec.add(FormField { name: "password", kind: .Password })
spec.add(FormField { name: "confirm", kind: .Password })
spec.clean_field("confirm",check_confirmation)
```

For logic that needs all validated fields, set `spec.finish` to a `fn(mut PresentedForm) -> Option<Map<str,FormValue>>`. It runs after the simpler `clean` callback. Returning `.None` preserves in-place edits made with `set_cleaned(name,value)?`. Returning `.Some(values)` replaces the cleaned dictionary. Use `add_error(.Some(name),message)?` for one field or `add_error(.None,message)?` for the entire form. A field with errors stays out of the cleaned data even if the replacement contains that key.

## Composite fields and typed submissions

`add_multi` combines related scalar controls into a `MultiValueField`. It applies the individual validators, calls the optional `compress` function, then runs `validators` on the combined value. Set `require_all = false` to honor individual required flags. A component can supply its own `incomplete` error message. The default control names end in `_0`, `_1` and so on. The form prefix applies to every control.

```blood
let period = MultiValueField {
    name: "period",
    fields: [
        .Scalar(FormField { name: "start", kind: .Date }),
        .Scalar(FormField { name: "end", kind: .Date, required: false }),
    ],
    widget: MultiWidget { controls: [Widget { kind: .Date },Widget { kind: .Date }] },
    require_all: false,
}
let spec = FormPresentation.new("Period")
spec.add_multi(period)
let form = spec.present_values([("period",.Many([.Text("2024-01-01"),.Null]))])?
assert form.is_valid()
```

Use `present_values` to submit a typed mapping with explicit scalar and list values. A multiple-choice field expects `.Many` here. For browser submissions keep using `present`, which collects repeated keys through the widget. The third argument to `present_values` accepts named `FileInput` values. Keep composite widgets to scalar and split datetime inputs. Provide uploads as separate file fields.

## Styles and error output

Set `renderer_style`, `form_style` or `instance_style` on the declaration, or `style` on a particular field. The first matching style wins in order of field, instance, form and renderer. A `BoundStyle` can supply a label suffix, label class and wrapper class. The normal renderer and `Context.set_form` both use these settings.

`ErrorList.new()` accepts a list of messages. `append(message,code,params)` also accepts named interpolation parameters. `as_data()` returns typed `FormIssue` values and `as_json()` includes codes. `json()` emits a simpler array of strings and embedded field dictionaries. `ErrorDict.new()` accepts entries through `set(name,list)` and `set_message(name,html_value)`. Either error container can be cloned, rendered directly or passed to a template with `as_html()?`. Use `form.with_renderer().error_list(.Some(name))?` for a field or omit the name for non-field errors.

Plain help and error text is escaped. Only mark trusted application markup with `HtmlValue { text: ..., safe: true }`, using `set_help` or an explicit HTML error. Never grant that flag to interpolated request data. The native tests include an intentionally trusted fixture to match Django's escaping tests.

## Rendering

`render` accepts `.Div`, `.List`, `.Table` or `.Paragraph`. It returns rows, leaving the enclosing form, CSRF token, submit button and enclosing table or list to the caller. Hidden inputs are attached to the last row. Hidden errors are promoted for display without modifying the field's own validation results.

`field("language")?.subwidgets()` yields options with labels, IDs and selection metadata. `tag()` emits the control alone. `render()` includes the label for radio buttons and checkboxes. To use a non-default widget once, call `as_control(.Textarea)` or `as_hidden()`. `as_html()` returns the rendered HTML marked safe. Supply widget configurations and safe labels only from trusted application code.

## Boundaries and verification

This API uses explicit typed declarations and values. It has no Python descriptor or metaclass machinery. It accepts a single uploaded file per field, keeps choice keys as strings, and does not run model saves or storage operations. Raw HTML help text is escaped. Multi-file validation and specialized file rules remain separate `FileField` operations.

Run the following inside `framework` after installing dependencies.

```sh
blood test --frozen --engine native forms*tests.blood client_forms_tests.blood widgets_options*tests.blood
```

The ported tests use Django 5.2.20 form and choice widget fixtures. Their HTML comparison normalizes indentation, attribute order, CSS class order and optional trailing slashes. It is specific to those fixtures. The static Unicode expected markup includes spaces between adjacent quoted attributes that Django’s parser separates implicitly. Python dictionaries are represented using query pairs or `MultiValueDict`. Python field subclasses are represented by explicit field declarations and `inherit`.

The core form tests use [semantic HTML assertions](testing.md). The error-list adaptation uses native vector messages and keeps its related label because the original also checks Python list inheritance. Object identity, arbitrary Python subclasses and cyclic Python context evaluation remain outside these typed APIs.
