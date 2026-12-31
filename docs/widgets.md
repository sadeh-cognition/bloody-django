# Form widgets

Use [Widget](../framework/widgets.blood) to render individual controls from typed [form values](formfields.md). `Form.widget_field` reuses the field name, label, initial data, choices, required and disabled state. It preserves repeated submissions and omits passwords. `render_widget_fields` uses labels for single inputs and fieldsets with legends for groups. Hidden controls are placed inside the final visible row, or returned alone when all fields are hidden.

```blood
let form = briar.Form.new()
form.add(briar.FormField {
    name: "tags", kind: .MultipleSelect,
    choices: [("local", "Local news"), ("arts", "Arts & culture")],
})
form.bind([("tags", "local"), ("tags", "arts")])
let control = briar.Widget { kind: .Checkboxes }
if form.widget_field("tags", control) is .Some(bound) {
    let markup = briar.render_widget_fields([bound.clone()])
    assert markup.contains("<legend>Tags:</legend>")
    assert markup.contains("Arts &amp; culture")
}
```

This renderer only creates controls and labels. The application supplies the outer form, CSRF token, help text and errors. Keep using `Form.render()` for the existing compact layout with validation errors. Validation, coercion and permission checks remain separate. Always validate submitted choices even if the page displayed only allowed options.

## Rendering and binding

- `Widget.render(name, value, extra)` returns one HTML fragment. Configure `attrs` in the widget, then override individual attributes with `extra` for one render. A `WidgetAttr` has a name and a text value, or a `flag` with `.Some(true)` to emit a bare attribute and `.Some(false)` to omit it. Attribute names, types, URL destinations and behavior belong to trusted application code. Ordinary text and attributes are escaped. A `safe` marker bypasses escaping and is only suitable for a reviewed literal. Never mark request data safe.
- Choose `.Text`, `.Number`, `.Search`, `.Tel`, `.Email`, `.Url`, `.Color`, `.Password`, `.Hidden`, `.MultipleHidden`, `.Textarea` or `.Checkbox` for simple controls. A password value is omitted unless explicitly enabled for a standalone widget. Supply `check_test` for a custom checkbox predicate.
- `.Select`, `.SelectMultiple`, `.Radio` and `.Checkboxes` use `WidgetChoice` entries. Values compare by string representation. Adjacent choices with the same nonempty group form an option group. Single-select widgets match the first eligible value. Checkbox and radio options get indexed IDs when the parent has an ID. Checkbox groups omit browser-required flags to avoid requiring every box. `.NullBoolean` renders three states.
- `.Date`, `.Time`, `.DateTime`, `.SplitDateTime` and `.SplitHiddenDateTime` format civil date and time values. Default output uses whole seconds. Format directives cover `%Y`, `%m`, `%d`, `%H`, `%M` and `%S`. Split controls support separate `date_attrs`, `time_attrs`, `format` and `time_format`. Set `language` to `de` or `de-at` for German date order and null-boolean labels. This limited formatting does not convert time zones.
- `value_from_data(query, name)` extracts text, boolean or repeated values from a QueryDict. `value_omitted_from_data(query, files, name)` distinguishes absent controls from unchecked or unselected controls. Use explicit typed values for split date and time rendering.

## File controls

Use `Widget.file()`, `Widget.file([], .Clearable)` or `Widget.file([], .Multiple)`. The constructor returns a Result and rejects a conflicting multiple attribute on a single-file widget. Set the form encoding to `multipart/form-data`. For an initial file, set a trusted `file_url` and `file_label` on a clearable widget. Only expose an authorized application URL. File bytes and storage keys have no place in the form markup.

`file_input(query, files, name)` extracts a single FileInput for `FileField.validate`, including the clear flag and a conflict if both clearing and replacing were requested. `files_from_data(files, name)` returns every match in multiple mode and the last match in single mode. Validate all files with `FileField.validate_many`. For strict single-file storage, pass the original unfiltered request files to [PrivateUploadStore.save](uploads.md), which rejects duplicates.

## Verification and boundaries

Run from the framework directory.

```sh
blood test --frozen --engine native widgets_tests.blood widgets_django_tests.blood forms_choice_widget_tests.blood
```

[The generator](../compatibility/port_widgets.py) replays reviewed widget rendering and fieldset methods in Django 5.2.20. It checks the original HTML assertions before emitting static Blood tests with Django's render results. Fieldset fixtures omit only template layout whitespace and are checked with Django's HTML comparison. The [native constructor tests](../framework/forms_choice_widget_tests.blood) exercise [ordered mappings, option groups and generator sources](form-choices.md) directly. See [form presentation](form-presentation.md) for additional controls. Python widget subclasses and alternate template engines remain outside this API.
