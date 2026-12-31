# Displaying a collection of forms

`FormSetPresentation` combines [bound forms](form-binding.md) with `FormSetOptions`. It produces typed cleaned values, management inputs, a blank row template and per-row errors. Use the existing `FormSet` and model formsets for their separate persistence APIs.

```blood
let choice = FormPresentation.new("Choice")
choice.add(FormField { name: "choice" })
choice.add(FormField { name: "votes", kind: .Integer })

let spec = FormSetPresentation { prototype: move choice }
spec.options.prefix = "choices"
spec.options.extra = 2
spec.options.can_order = true
spec.options.can_delete = true

let empty = spec.present()?
let markup = empty.render(.Div)?

let post = QueryDict.from_pairs([
    ("choices-TOTAL_FORMS","1"), ("choices-INITIAL_FORMS","0"),
    ("choices-0-choice","Calexico"), ("choices-0-votes","100"),
])
let group = spec.present(.Some(post.clone()))?
if group.is_valid() {
    let values = group.cleaned_data()?
    assert values[0].lookup("votes") == .Some(.Integer("100"))
}
```

## Receiving a submission

Supply the same trusted initial rows as the second argument on GET and POST. Use a vector of rows, each holding `(str,FormValue)` pairs. The third argument accepts uploaded parts. A formset can report `is_multipart()` and `media()` even when it contains zero visible forms.

`present()` validates a submitted group immediately. `FormSetRequest` supports delayed validation for diagnostics. Its `repr()` reports unknown validity until `full_clean()` or `is_valid()` runs. Call `full_clean()` again after changing a request's input or configuration.

- `group.errors()` returns the field errors of each nondeleted form. `group.non_form_errors().render()?` gives the group-level errors. Include this separately when building your page.
- `group.cleaned_data()?` includes blank extras and deleted rows. The returned maps retain typed values, with files in the corresponding form's `uploads`.
- `group.cleaned_rows()` excludes deleted rows and unchanged extras, strips `ORDER` and `DELETE`, and applies stable ordering. Each row has an original index and string pairs for ordinary controls. Use the index for uploaded files, trusted object identity or typed values. This method returns an empty list for an invalid submission.
- `spec.clean` receives all rendered forms for cross-row checks. `spec.options.clean` uses the existing string row callback. `get_arguments` and `configure` allow per-row variations. The template row receives an absent index. The supplied configuration is trusted application code.
- `FormSetPresentation.limits` computes the allocation cap from a configurable default and maximum. Default validation matches `FormSetOptions.django()`. Enable `validate_min` or `validate_max` when counts must be enforced. The server rejects duplicate or malformed management counts and mismatches against trusted initial rows. The absolute cap cannot exceed 10,000 rows.

## Rendering

`group.render()?` emits the management inputs and rows. Choose `.Table`, `.List`, `.Paragraph` or `.Div`. Provide the outer form element, CSRF input, table or list wrapper and submit button in your view. For manual assembly render `group.management_form` exactly once, then `group.render_rows(layout)?`. For browser-added rows use `group.empty_form.render()?`, replace `__prefix__` with the current total and increment `TOTAL_FORMS`. The empty form is always unbound.

Templates can receive a rendered form directly. The default HTML is exposed through `{{ form }}`. Iteration over the form yields each field. Iteration over a field yields its widget options. Labels, help text and choice values remain ordinary escaped text. A widget fragment is trusted only after the framework has escaped its supplied data.

```blood
let view = group.item(0)?
let ctx = Context.new()
ctx.set_form("form",view)?
let source = "{% for field in form %}{{ field.errors }}{{ field.label_tag }} {{ field }}{% endfor %}"
let rows = render_template(source,ctx)?
```

`FormRenderer` contains an application template engine and optional form, field, error and formset template names. The explicit renderer on a formset takes priority over each form's `FormRenderOptions`. A custom formset wrapper can access `formset.management_form`, `formset.non_form_errors` and `formset.empty_form`, then iterate over `formset`. A custom field template receives `field`. A custom error list template can iterate over `errors`. Keep template sources under application control.

## Verification and scope

From `framework` run `blood test --frozen --engine native formset_present*.blood template*tests.blood`. Native tests exercise all 40 previously outstanding formset methods plus 20 renderer and form template methods from Django 5.2.20. Of these 60 methods, 54 have direct labels. Six use related labels because the locked Python reference environment skips them. The six Django `TestIsBoundBehavior` methods require Jinja2 in the Python reference environment. The reference invocation can use `uv run --locked --with Jinja2==3.1.6 python upstream.py` followed by the archive and selected labels.

The native implementation uses explicit factories, typed arguments and renderer configuration in place of Python classes and mutable globals. Renderer propagation tests use distinct working Blood templates. The reference suite's Jinja2 configuration does not imply support for the Jinja2 language. The split datetime test supplies a repeatable callback. The presentation API inherits the individual form layer's single-file and string choice-key limits. It does not write models or files.
