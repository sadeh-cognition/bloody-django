# Editing and listing records

Use `EditView.methods()` or `FormView.methods()` when registering an editing route. List views accept GET, HEAD and OPTIONS. Pass requests through `Gateway` so the host, origin, CSRF token and body limit are checked before dispatch. The examples below assume the application has already loaded a trusted session and checked the current user's access to the selected library. The database, queries, templates and request remain application-owned.

## Update one book

Use a route such as `/books/<int:pk>/edit/`. The `book` table in this example has a title and an integer library ID.

```blood
let view = briar.EditView {
    action: .Update,
    forms: briar.ModelFormMixin { fields: .Only(["title"]) },
    app_label: "library",
    columns: ["title"],
    success_url: "/books/{id}/",
}
let query = model.objects()
query.filter("library_id",.Eq,"$library_id")
let result = view.dispatch(req,mut db,query,templates,briar.Context.new())?
return result.response
```

Place this markup in `library/book_form.html`, or pass an explicit `template_name` to the view.

```html
<form method="post">
  {% csrf_token %}
  {{ form }}
  <button type="submit">Save</button>
</form>
```

The renderer escapes values and supplies the CSRF cookie on form responses. The POST form body cannot select a different row. Use `pk_argument` to change the route parameter, or provide a trusted `object_id` for a fixed object. Missing and out-of-scope targets return 404. The view accepts unsliced, nondistinct queries with integer primary keys.

`forms.fields` selects writable columns. For richer form definitions, set `forms.form_class` to `.Some(ModelFormOptions { ... })` instead. These are mutually exclusive. Use [model form options](model-forms.md) for field types, errors, related choices and many-to-many links. Supply a `prefix` to isolate several forms on one page. The optional `setup_form` hook receives a fresh mutable model form and template context before binding or preparation.

`columns` is a separate allowlist for projected object context and redirect placeholders. IDs are always available. On GET and invalid submissions, `result.context` includes the presented form and template name. `get_object()` and `get_object("book")` expose the same projection. Set `context_name` to change the second name. Create pages have no current object.

## Creation and deletion

- Choose `.Create` for additions and `.Delete` for removals. For a required server-owned column on create, set `create_values` to `[("library_id","$library_id")]` from trusted application data. A column in this list cannot also be a submitted field.
- Create and update recheck the saved row against the original scope. If it no longer matches, the transaction rolls back. Include only visibility conditions that should remain true after the write. Handle `ModelFormError.Stale` as a conflict. The snapshot covers changes during this request. A separate version check is needed between a browser GET and a later POST.
- Delete renders `library/book_confirm_delete.html` by default. GET never deletes. The default delete action accepts POST and DELETE. Set `confirmation` to `.Some(FormMixin { ... })` for a validated confirmation form. This restricts deletion to a valid POST and rejects DELETE with 405. A failed submission re-renders field and non-field errors.
- Set `policy` to `.Some(AccessPolicy { ... })` and pass `.Some(principal)` as the final dispatch argument to integrate access checks. Without a principal the policy evaluates an anonymous request. Without a policy the application must enforce access itself. `protect_writes_only` allows unrestricted reads through the supplied query, so enable it only for public forms.
- Use local absolute paths for `success_url`. `/books/{pk}/` and `/books/?deleted={id}` demonstrate interpolation. Placeholder values are escaped as URL components. Create and update can use an `absolute_url` callback returning an optional local path, for instance via `reverse()`. Deletion requires an explicit success URL. An invalid redirect prevents a committed write.

## Plain forms

```blood
let contact = briar.FormPresentation.new("ContactForm")
contact.add(briar.FormField { name: "email", kind: .Email })
let view = briar.FormView {
    forms: briar.FormMixin { form_class: .Some(move contact) },
    template_name: "contact.html",
    success_url: "/done/",
}
let result = view.dispatch(req,templates,briar.Context.new())?
return result.response
```

A successful plain form redirects. Set `form_valid` to a function taking `WebRequest` and a mutable `PresentedForm` to add late errors or return a custom response. When application processing needs additional services, use `forms.get_form(req)?` to bind directly and handle the validated values in the application. GET and HEAD leave the form unbound. POST uses the gateway's parsed fields and uploads. PUT accepts URL-encoded fields with a separate 1,000-field cap and requires the gateway's CSRF header. This view does not implement JSON binding.

## Lists and pagination

```blood
let list = briar.ListView {
    app_label: "library",
    columns: ["title"],
    paginate_by: 20,
    orphans: 2,
}
let page = list.dispatch(req,mut db,query,templates,briar.Context.new())?
return page.response
```

`ListView.render` still returns the response alone. `dispatch` also provides `context` on success with a single `object_list`, its aliases, the chosen template, `paginator`, `page_obj` and `is_paginated`. For a `book` queryset, `rows("book_list")` returns a copy of the selected records. `has_list` checks whether a name resolves to the list. Only projected fields are present. Use `dispatch_items` with an explicit template and a slice of `Record` values for in-memory collections.

The route argument takes precedence over the same query parameter. A page value of `last` selects the last page. Short trailing pages with at most `orphans` items merge into the previous page. Set `page_parameter` to change the default `page` key. The optional `pagination` callback adjusts size and orphan count, while `paginator_factory` creates a custom paginator for the actual count. Invalid pages return 404 with a separate `reason` for application diagnostics. This string can contain user input. Escape it before displaying it.

The query-backed implementation counts the filtered collection and limits the data query to the selected slice. Without `paginate_by`, all selected rows are loaded. Use a deterministic ordering with a unique tie breaker for stable results.

See the [gateway tests](../framework/generic_edit_forms_tests.blood), [scope and rollback cases](../framework/generic_edit_safety_tests.blood) and [list examples](../framework/generic_list_tests.blood). From the framework directory run `blood test --frozen --engine native --asan generic_*tests.blood views_tests.blood`.

## Canonical URLs by model

An application can register an absolute URL function for an `app_label.model_name`. The lookup uses a case-insensitive label. A duplicate registration is an error. Each function receives a record and can return a path or `.None`.

```blood
fn book_url(book: briar.Record) -> Option<str> {
    let key = book.get("pk")
    .Some("/library/$key/")
}

let urls = briar.AbsoluteUrls {}
urls.register("catalog.book",book_url)?
let view = briar.EditView { action: .Update }
view.use_absolute_urls(urls,"catalog.Book")
```

Call `urls.get_absolute_url("catalog.Book",record)?` from an optional-returning function to get the same path directly. Pass a model's resolver as the optional third argument when it has a default. Configure a view after setting its default `absolute_url` callback. The matching override takes precedence over that callback. Explicit success URLs still win, and edit redirects still require a local target.
