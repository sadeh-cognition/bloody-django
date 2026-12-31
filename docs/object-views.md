# Request-bound views and single objects

## Scoped lookups

A `ViewQuery` describes the source shared by a list, archive or detail endpoint. Use a filtered queryset to preserve per-user visibility, or supply an explicit query provider for request-dependent filters. A provider returning `.Missing` or `.Error(reason)` stops dispatch without falling back to an unrestricted model. A supplied queryset takes priority over a supplied model.

```
let visible = books.objects()
visible.filter("published",.Eq,"1")
let source = briar.ViewQuery { name: "BookDetail", queryset: .Some(visible) }
let view = briar.SingleObjectView {
    detail: briar.DetailView {
        columns: ["id","title"], argument: "pk", app_label: "library",
    },
    template_name_field: "layout",
    allowed_templates: ["library/book_compact.html","library/book_feature.html"],
}
let result = view.dispatch(request,mut db,source,templates,briar.Context.new())?
```

The example assumes a `book` table with `published`, `title` and `layout` fields. Use `result.response` as the outgoing response. The lookup combines the scope with the URL's primary key or slug. Set `detail.query_pk_and_slug` to require both. A miss returns 404, duplicate matches raise `MatchError.Multiple` and a missing route parameter raises a configuration error. The optional selector field is read from the database, checked against the exact allowlist and omitted from the template context unless it also appears in `columns`. Empty selectors use the configured template or the conventional `library/book_detail.html`. Register only templates that are safe for this view and audience.

The `DetailContext` in `result.context` keeps the selected item, resolved template name and view definition. Access the record as `context.object()` or under its model name. Override the latter with `detail.context_name`. To publish only a custom model alias, set `include_object` to false and `alias_prefix` to a value such as `"custom_"`. For application-created records call `dispatch_item` instead. `context` accepts extra key/value overrides which take precedence over the definition's `extra_context` and can shadow an object alias. All projected fields are plain text rendered through the template engine.

`ListView.dispatch_source` and `ArchiveView.render_source` accept the same `ViewQuery`. For plain non-model lists, `view.bind_items(request, rows)` returns a `BoundList`. Pass a replacement list to `bound.dispatch(templates, initial, .Some(other_rows))` for one rendering without changing the configured rows.

## Per-request setup

`View.setup(request)` gives each invocation its own request and handler table. `args()` and `kwargs()` expose route parameters. Setup supplies GET as the HEAD handler when no explicit HEAD handler exists. An optional `fn(mut BoundView)` runs before dispatch and can supply application parameters. For an adapter receiving a raw HTTP method, `view.dispatch_method(method, request)` returns 405 for unsupported values. Use only a trusted transport's method, never an override from query or form input.

`TemplateView.bind(request)` captures the template, route parameters and extra context for inspection and rendering. Provide an optional `fn(WebRequest) -> str` to select from trusted template names. `bound.get(name)` returns a route or extra context value and `bound.render(engine, initial)?` renders the response.

The view tests distinguish direct Django behavior from adaptations of dynamic Python metadata and deferred model attributes. Column projection does not trigger lazy database reads.
