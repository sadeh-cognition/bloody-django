# Model formsets and inline editors

Use a factory when a group of rows needs [model form](model-forms.md) behavior, including field overrides, scoped related choices, multiple selections or deferred writes. The smaller [ModelFormSet API](formsets.md) remains available for scalar edits.

## Edit children of an authorized parent

This example assumes a book table with an integer primary key, a title column and an author foreign key. The view must authorize the parent and the operation, including additions and deletions. Pass the server-selected parent ID each time. Use a fresh batch for every GET and POST.

```blood
let fields = briar.ModelFormOptions {
    fields: .Only(["title"]),
    unique_together: [["author","title"]],
}
let settings = briar.FormSetOptions {
    prefix: "books", can_delete: true, extra: 2,
    max_num: 12, absolute_max: 20,
}
let factory = briar.inlineformset_factory(authors,books,fields,settings)?
let batch = factory.open(mut db,.Some(author_id))?
```

On GET, use `batch.render()?` inside a POST form with a CSRF token and submit button. For custom markup, include `batch.management_form()` once and use `batch.present(index)?.render(.Paragraph)` for each record. Keep the hidden ID and owner inputs. Form fields use the configured prefix and a zero-based index, such as `books-0-title`. A model formset uses `form` by default. Inline factories translate that default to the child table name followed by `_set`.

On POST, reopen the same authorized scope, apply CSRF protection and bind all submitted pairs. Preserve repeated keys for multiple selections.

```blood
batch.bind(mut db,req.post.pairs)?
if batch.is_valid() {
    let saved = batch.save(mut db)?
    let changes = saved.changes()
    // changes.inserted, changes.updated and changes.deleted contain IDs.
}
```

Re-render the bound batch on failure. `non_form_errors()` exposes group errors. `row(index)` returns a copy of the model form for inspection. `cleaned_rows()` gives valid nondeleted rows, including their original indices and order values. Multiple selection objects are available via `ModelForm.cleaned_many(name)`.

- If more than one child foreign key targets the parent, pass its name as the fifth argument to `inlineformset_factory`. A unique foreign key limits the group to one surviving form.
- `open(mut db,.None)` on an inline factory renders an unsaved parent and supports validation. It cannot select orphaned children or save. Save the parent, then reopen with its ID and bind again.
- `open(mut db,.Some(id),.None,initial)` supplies a vector of scalar initial pairs for each extra row, leaving stored rows intact. Use the same defaults on POST. To copy submitted data onto a different authorized parent, call `open(mut db,.Some(new_id),.None,[],true)`. This treats submitted rows as additions and discards posted IDs and owner values. Enable this only in an authorized create flow.
- For a standalone editor, use `briar.modelformset_factory(model,fields,settings,edit_only)?` followed by `open(mut db,.None,.Some(query))?`. An inline factory also accepts a third-argument query at open time, intersected with its parent filter. Queries must match the model and be unsliced. Query predicates limit access to existing records. They do not fill in tenant IDs or other values on inserts. Choose edit-only mode if additions are forbidden.

## Deferred saves and consistency

`save(mut db)?` applies deletes, edits, additions and many-to-many links in one SQLite write transaction. Commit checks the scope and original scalar values of each selected write or deletion. A stale record or failed constraint rolls back earlier writes. These checks cover changes between loading and writing in this request. A separate version check is needed to detect edits between a prior GET and a POST.

Use a deferred plan to set excluded columns from trusted application data. The plan index counts changed records to write, excluding deletions and untouched extras. Submitted fields, primary keys and inline owners cannot be assigned through `supply`.

```blood
let draft = batch.save(mut db,false)?
for i in 0..draft.len() {
    draft.supply(i,"editor","$editor_id")?
}
let changes = draft.commit(mut db)?
```

This example requires an excluded editor column. Do not copy arbitrary request fields into the draft. To write links separately, call `draft.commit(mut db,false)?` then `draft.save_m2m(mut db)?`. These are two transactions unless the caller already opened a transaction. The first step remains committed if the second fails outside a surrounding transaction. A successful save, including transfer to a deferred draft, consumes the batch for writes.

## Boundaries

The adapter uses integer IDs and foreign keys targeting the primary key. Database-side constraints should mirror configured uniqueness rules. The text projection does not distinguish an empty string from a nullable empty database value. Compound uniqueness checks skip missing columns and nulls. Ordering determines write order only. It does not update a position column.

Use explicit field lists and small form and choice limits. Related choices may require queries per displayed and submitted row. Posted counts never authorize an object. Unknown, repeated or out-of-scope identities and a mismatched inline owner fail validation even during deletion. Missing IDs on new rows are valid. The default limits enforce both counts. Use `FormSetOptions.django()` for Django's advisory limits and always retain a server-side absolute cap.

The [inline tests](../framework/formset_model_inline_tests.blood), [deferred writes](../framework/formset_model_draft_tests.blood) and [integrity checks](../framework/formset_model_integrity_tests.blood) exercise these behaviors. From the framework directory run `blood test --frozen --engine native --asan formset_model*tests.blood`.
