# Formsets and bulk editing

For typed model forms, inline child editing, copying an existing collection and deferred transactional writes, see [model formsets](model-formsets.md).

[FormSet](../framework/formset.blood) validates repeated forms under a prefix. [ModelFormSet](../framework/formset_model.blood) adds a server-selected queryset, object IDs, uniqueness checks and transactional SQLite persistence. See [field validation](formfields.md) for individual field types.

## Editing records

Build a fresh set for each request. Supply an authorized query and list every editable column explicitly. In this example the caller has already checked that the current user can edit choices for the given question.

```blood
let options = briar.FormSetOptions {
    prefix: "choices", can_delete: true, extra: 2,
    max_num: 20, absolute_max: 40,
}
let choices = briar.ModelFormSet.inline(
    mut db, question_model, question_id, choice_model,
    "question_id", ["choice_text"], options,
)?
choices.bind(mut db, req.post.pairs)?
if choices.is_valid() {
    let changes = choices.save(mut db)?
    // changes.inserted, changes.updated and changes.deleted contain database IDs.
}
```

On GET, skip binding. Render `choices.render()` inside a POST form with a CSRF token and submit button. On validation failure, render the bound instance with its errors. After a successful save, redirect or reload the records. The same instance rejects another save.

For standalone records, use `ModelFormSet.new(mut db, query, fields, options, edit_only, fixed)`. The query limits which existing objects can be changed. By default new rows are allowed. Use `edit_only: true` to skip additions. The `fixed` pairs apply trusted server values to new records, for instance an owner ID. A query filter alone does not populate new rows. The inline constructor applies both the parent filter and fixed foreign key. Application code remains responsible for authorization and any restrictions on editable relationships.

- `forms()` returns a copy for inspecting the formset. `records()` returns the projected initial data with the ID first.
- `pending()` returns changed rows. `save(mut db,false)` previews affected existing IDs without writing. New IDs are assigned only during commit.
- Existing IDs must appear exactly once per initial row and belong to the supplied queryset. Duplicate and unknown IDs fail validation even when marked for deletion. New forms cannot select an existing ID.
- Saves compare the query's projected values with the snapshot taken when the set was constructed. This catches changes between construction and saving. It does not detect edits made between a prior GET and a subsequent POST. The text projection treats SQL NULL and empty strings alike. Empty nullable fields save as SQL NULL.
- The write transaction rolls back on constraint errors. Single-column uniqueness is also checked during binding. Complex database constraints can still reject the save. This API supports integer primary keys and scalar model columns. It does not automatically save many-to-many relations or persist the ORDER field.

## Managing repeated forms

For non-model forms, use `FormSet.new(prototype,options)`, call `initial(rows)` with trusted records on both GET and POST, then `bind(pairs)` on POST. The posted initial count must match those records. `render()` includes the management inputs. For a custom layout, include `management_form()` exactly once and use `render_rows(.Div)` or `render_rows(.List)`. To add a row in JavaScript, replace `__prefix__` in `empty_form()` with the current TOTAL_FORMS index and increment that count.

Default options enforce both configured limits and reject overflow before allocating rows. `FormSetOptions.django()` uses Django's display-only limits, retains up to the absolute cap on overflow and always rejects submissions above that cap. Toggle `validate_min` and `validate_max` to enforce the displayed bounds. Client-provided minimum and maximum inputs never override server policy. Customize errors with `too_many_forms`, `too_few_forms` and `missing_management_form`. Limit messages accept `%(num)d`.

A `clean` callback accepts `[FormSetRow]` and returns an optional error string. It runs after successful field and count checks, including on an empty set. `total_error_count()` counts row and formset errors. `all_valid(groups)` checks several bound groups. `ordered_forms()` places blank order values last and breaks ties by original index. `deleted_forms()` includes deleted extra rows, while `deleted_indices()` identifies only original records. `cleaned_data()` includes control fields and blank extras. Use `cleaned_rows()` to omit both controls and deleted or untouched extra forms.

Run `blood test --frozen --engine native formset*_tests.blood` from the framework directory. The [formset examples](../framework/formset_parity_tests.blood) and [model tests](../framework/formset_model_tests.blood) include Django 5.2.20 ports and native regression checks.
