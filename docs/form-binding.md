# Binding and rendering a form

`FormPresentation` connects typed field validation to widgets. Define it once, then call `present()` on each request. The resulting `PresentedForm` owns that request's fields, errors and cleaned values. A GET uses `present()?`. A POST uses `present(.Some(post))?`, even when the submitted dictionary is empty.

```blood
let registration = FormPresentation { name: "Registration", prefix: "signup" }
registration.add(FormField { name: "email", kind: .Email })
registration.add(FormField { name: "language", kind: .Select,
    choices: [("en","English"),("de","Deutsch")] }, .Some(Widget { kind: .Radio }))

let empty = registration.present(.None,[("language",.Text("de"))])?
let markup = empty.render(.Div)
let post = QueryDict.from_pairs([("signup-email","user@example.com"),("signup-language","de")])
let submitted = registration.present(.Some(post))?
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

## Rendering

`render` accepts `.Div`, `.List`, `.Table` or `.Paragraph`. It returns rows, leaving the enclosing form, CSRF token, submit button and enclosing table or list to the caller. Hidden inputs are attached to the last row. Hidden errors are promoted for display without modifying the field's own validation results.

`field("language")?.subwidgets()` yields options with labels, IDs and selection metadata. `tag()` emits the control alone. `render()` includes the label for radio buttons and checkboxes. To use a non-default widget once, call `as_control(.Textarea)` or `as_hidden()`. `as_html()` returns the rendered HTML marked safe. Supply widget configurations and safe labels only from trusted application code.

## Boundaries and verification

This API uses explicit typed declarations and values. It has no Python descriptor or metaclass machinery. It accepts a single uploaded file per field, keeps choice keys as strings, and does not run model saves or storage operations. Raw HTML help text is escaped. Multi-file validation and specialized file rules remain separate `FileField` operations.

Run the following inside `framework` after installing dependencies.

```sh
blood test --frozen --engine native forms_present*.blood widgets_options*.blood
```

The ported tests use Django 5.2.20 form and choice widget fixtures. Their HTML comparison normalizes indentation, attribute order, CSS class order and optional trailing slashes. It is specific to those fixtures. The static Unicode expected markup includes spaces between adjacent quoted attributes that Django’s parser separates implicitly. Python dictionaries are represented using query pairs or `MultiValueDict`. Python field subclasses are represented by explicit field declarations and `inherit`.
