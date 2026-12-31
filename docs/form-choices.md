# Field choices and translated forms

Use `ChoiceField` to keep validation and rendering on the same set of options. A provider reads request-local data when you construct a new form. Each call to `add_to` evaluates the provider once. The validator uses the group's member keys. The widget keeps the group labels.

```blood
fn request_options(mut state: Record) -> ChoiceSource {
    let code = state.get("code")
    let label = state.get("label")
    .Rows([.Group("Available",.Pairs([(move code,move label)]))])
}

let definition = ChoiceField.new("region",.Provider(request_options))
let state = Record.new()
state.set("code","nw")
state.set("label","Northwest")
let spec = FormPresentation.new("Region")
definition.add_to(mut spec,mut state)?
let form = spec.present(.Some(QueryDict.from_pairs([("region","nw")])))?
assert form.is_valid()
assert form.render().contains("<optgroup label=\"Available\">")
```

- Set the third argument of `ChoiceField.new` to `true` to accept multiple selections. For a standalone control, use `resolve(mut state)` or `bind()` with empty state.
- `ChoiceSource` supports ordered pairs and rows, `ChoiceMapping`, enum adapters, generators and providers. See [the definitions](../framework/utils_choices.blood). There is one level of grouping. Adjacent groups with equal labels share a widget group. Validation keys are strings.
- `Widget.with_choices(source)` creates a snapshot suitable for repeated rendering. `optgroups(name,value,attrs)` returns indexed groups and their controls, including checked or selected attributes. Ungrouped options each have their own unlabeled group.
- `FormField.clean_typed(value)` accepts native `FormValue` data. Use `.Many` for a multi-select and `.Integer("1")` for a typed integer. `clean_string_value` invokes an application-supplied conversion function before character field validation. `FormValue.repr()` handles list-style string conversion for common form values. It is not a general Python object serializer.
- `FormField.widget_attrs(widget)` reports the attributes inferred from field limits. A decimal number input uses its scale to choose a default step, respecting a widget's explicit step. A text input can receive length limits. `configure_widget` returns the configured copy. `FormPresentation.add` also applies this logic.

## Filesystem choices

Use `FilePathField` with the `std.sys.Fs` capability. Provide an application-owned directory. A list operation returns an ordered snapshot.

```blood
let config = FilePathField {
    path: "/srv/catalog", recursive: true,
    pattern: r"\.csv$",
}
let field = config.field("dataset")?
let spec = FormPresentation.new("Import")
spec.add(field)
```

The match expression applies to basenames. File values include the configured path and labels are relative to that directory. Use `allow_folders` and `allow_files` to control inclusion. Traversal skips special entries, symlinks reported by the filesystem and `__pycache__`. A default budget of 10,000 directory entries limits traversal. Exceeding it fails the operation. For optional fields set `required: false` to include the blank option.

Full paths appear in the HTML. Use this control only when those names can be disclosed to the form's users. Validate the submitted value against the appropriate snapshot. Independent file-open and authorization checks still apply, especially if files may have changed since validation.

## Translating a bound form

```blood
let catalog = Catalog.new()
catalog.add("de","username","Benutzername")
let language = Translator.new(catalog,"de")
let spec = FormPresentation.new("Account")
spec.add(FormField { name: "username" })
let view = TranslatedForm.new(spec.present()?)
view.label("username",gettext_lazy("username"))?
assert view.render(language,.Paragraph)?.contains("Benutzername:")
```

The same view can render several languages without rerunning validation or initial-value providers. Register translated options with `choice_label(field,key,message)`. Error strings are looked up as complete messages. For parameterized messages, prepare the translation before inserting application data. Captions are escaped, while validation keys and submitted values remain unchanged.

## Verification

Run the following inside `framework`.

```sh
blood test --frozen --engine native forms*tests.blood widgets*tests.blood
```

Typed constructor cases and original expected markup are checked in as native tests. The generators for older scalar and widget fixtures leave these cases to the native tests. The directory suite recreates Django's sample files and directories in `std.sys.MemFs`. No host files are required.
