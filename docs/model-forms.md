# Model forms

Use a `ModelForm` for one SQLite row. See [model formsets](formsets.md) for a collection or an inline editor. A fresh form belongs to one request. The application controls the model, allowed fields, edit query and related choices.

## Create and edit

This example uses an in-memory database. A deployed app should create its tables through migrations and pass its existing database handle to the form.

```blood
provide { std.sys.Host } {
    let db = briar.open_database(":memory:")?
    defer bsqlite.Database.close(move db)
    let model = briar.Model { table: "post", fields: [
        briar.Field { name: "slug", kind: .Text, unique: true, max_length: 80 },
        briar.Field { name: "published", kind: .Boolean, default_value: .Some("0") },
    ] }
    model.create(mut db)?
    let config = briar.ModelFormOptions {
        fields: .Only(["slug"]),
        kinds: [("slug",.Slug)],
    }
    let create = briar.ModelForm.new(model,config)?
    create.bind(mut db,[("slug","first-entry"),("published","1")])?
    assert create.is_valid()
    let post = create.save(mut db)?
    assert post.value("published") == .Some("0")
    let id = post.id() ?? 0

    let editable = model.objects()
    editable.filter("published",.Eq,"0")
    let edit = briar.ModelForm.edit(mut db,editable,id,config)?
    edit.bind(mut db,[("slug","updated-entry")])?
    let pending = edit.save(mut db,false)?
    let updated = pending.save(mut db)?
    assert updated == id
}
```

For POST data, pass `QueryDict.entries()` to `bind`. Check `is_valid()` before saving. `form.form().error_list(name)` returns messages for one field. An empty field name addresses form-wide errors. `render()` uses the current input and errors. The caller supplies the form element, CSRF token and submit control.

A scoped edit loads one row from the unsliced query. Build its filters from server-side authorization rules. A posted ID never changes the target. During a save the transaction repeats the scoped query, compares the fetched values with the original snapshot, and rechecks foreign keys and uniqueness. A changed snapshot or revoked choice raises `ModelFormError.Stale`. Handle it by refreshing the form for the user. This comparison uses the database adapter's text projection, which collapses NULL and empty strings. It does not detect changes before the form was constructed, or changes later reverted to identical values.

## Select and derive fields

- Use `.Only([...])` for an explicit list in display order. An empty list selects no model columns. `.All` or `exclude: .Some([...])` also includes future editable model fields. Both the constructor and `modelform_factory` require an explicit selection or exclusion.
- `non_editable` hides fields from automatic selection and rejects an explicit request for them. The generated primary key is never writable. Extra `declared` form fields can validate request data, including an override of a field outside the selected set. Only selected model fields are persisted.
- Set `kinds`, `labels`, `help_texts`, `widgets`, `localized`, `messages`, `media` and `prefix` in the options. Use `declared` for a complete replacement field. A `callback` can refine or omit a generated definition. A `clean` callback runs after field validation and can add errors to the form.
- `fields_for_model` derives fields without creating a bound form. `presentation()`, `bound_fields()` and `media()` expose the corresponding presentation objects. `set_selection` accepts trusted JSON configuration for fields, exclusion or localization.
- Optional fields with model defaults distinguish an omitted input from an explicit empty string. An omitted checkbox means false. Nullable empty values save as SQL NULL. A draft represents field values as optional strings, with booleans encoded as 0 or 1.

## Scope related choices

```blood
let allowed = writers.objects()
allowed.filter("archived",.Eq,"0")
let choices = briar.ModelChoiceField.new(allowed,"name")
let config = briar.ModelFormOptions {
    fields: .Only(["title","author"]),
    relations: [("author",choices)],
}
let form = briar.ModelForm.new(books,config)?
form.prepare(mut db)?
let html = form.render()
```

A relation uses the foreign model's integer ID. Supply a filtered `ModelChoiceField` to limit available IDs and choose a label. Without an explicit relation the default is every row in the referenced table, labeled by ID. Call `prepare` before rendering an unbound form. Binding always refreshes available choices. Limit menus to small datasets. The default cap is 1,000 options.

A standalone `ModelChoiceField` also accepts alternate lookup keys, optional blank labels, custom label callbacks and multiple input. The field reads fresh rows for each validation. `clean` accepts a key, a selected object, JSON or an empty input. `clean_many` deduplicates values and queries for them together. Treat returned model options as server-side objects because their data can include fields outside the displayed label.

## Save many-to-many links

Declare each relation with a form name, its `ManyToMany` definition and a label column. Include that name in the field selection. The example uses an in-memory database. For an application, migrate the intermediary model and create the pair index during setup.

```blood
provide { std.sys.Host } {
    let db = briar.open_database(":memory:")?
    defer bsqlite.Database.close(move db)
    let posts = briar.Model { table: "post", fields: [
        briar.Field { name: "title", kind: .Text },
    ] }
    let tags = briar.Model { table: "tag", fields: [
        briar.Field { name: "name", kind: .Text, unique: true },
    ] }
    let links = briar.ManyToMany.new(posts,tags,"post_tag")?
    posts.create(mut db)?
    tags.create(mut db)?
    links.through().create(mut db)?
    links.ensure_indexes(mut db)?
    let tag = tags.insert(mut db,[("name","News")])?

    let pick = briar.ModelManyField.new("tags",links,"name",false)
    let options = briar.ModelFormOptions {
        fields: .Only(["title","tags"]),
        many: [pick],
    }
    let form = briar.ModelForm.new(posts,options)?
    form.bind(mut db,[("title","New post"),("tags","$tag")])?
    let pending = form.save(mut db,false)?
    let post = pending.save(mut db)?
    assert links.ids(mut db,post)?.is_empty()
    pending.save_m2m(mut db)?
    assert links.ids(mut db,post)? == [tag]
}
```

Choose the transaction boundary deliberately.

- `form.save(mut db)?` saves the owner and selected links together. A failed membership change rolls back the owner write.
- `form.save(mut db,false)?` returns a draft. Use `pending.save_all(mut db)?` to commit the owner and links together later.
- The example splits those writes across `pending.save` and `pending.save_m2m`. The latter belongs to the draft that holds the saved owner ID. A failure during this second step leaves the first write committed unless an outer transaction rolls back. The link step checks the saved row, edit scope and original memberships again.

Repeated form values select multiple targets. An omitted optional multiple select clears its editable memberships. Excluding the relation leaves it untouched. A disabled field uses its server-side initial selection. Configure `pick.choices.query` or `pick.choices.limit_choices_to` to constrain the available targets. Existing links outside that query are preserved. Callbacks run during preparation and validation and must be safe to repeat. The limit on choices also applies to the original membership count, including hidden links.

Use `pick.choices.key` for a stable, unique lookup column such as a slug. Joins still store integer IDs. Set `pick.through_defaults` for required columns of a custom intermediary. Only new memberships receive these values. `pick.initial` accepts selected keys for new forms, and `pick.initial_query` accepts a function returning an initial target query. Call `prepare` before rendering. Restrict any initial query to records the caller can see.

Read `form.initial_many(name)`, `form.cleaned_many(name)` and `form.many_changed(name)` for the initial keys, validated target snapshots, and change status. `model_to_dict(mut db,scope,id,options)?` returns selected scalar values and eager related snapshots. Later database edits leave this result unchanged. Keep those snapshots server-side.

Standalone multi-choice controls can use `select_many` to access both the validated rows and the deduplicated query. `bind_many` handles repeated inputs, optional hidden initial controls and change detection. Submitted hidden values never authorize a choice. Validate against the scoped target query when saving.

## Persistence boundaries

`save(mut db,false)` returns an unsaved `ModelDraft`. Its `save` method commits the validated scalar columns. `construct_instance(.Only([...]))` can narrow those values further. `full_clean()` reports missing nonnullable values on a draft. It does not run an arbitrary model validation pipeline. The database enforces its own constraints and defaults when saving. The same form or draft refuses another committed save. Avoid retaining independent copies of pending writes.

Single-column uniqueness comes from `Field.unique`. Configure cross-field validation with `unique_together`. Keep matching database constraints for writes made through other paths. Validation skips incomplete groups and SQL NULL values. The supported storage kinds are text, signed integers, booleans and foreign IDs. Richer validation can use form kinds on text columns. Automatic file persistence, Python metaclasses and model inheritance remain outside this API.

Run the native checks from `framework/`.

```bash
blood test --frozen --engine native --asan model_form*tests.blood model_choices_tests.blood
```
