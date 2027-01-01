# Admin choice widgets and inline previews

Use `ModelAdmin.related_choices` with an ordered, permission-scoped query and a label column. It fetches identifiers and labels from SQLite, preserves query order and filters, and wraps the resulting control in the related-object container. This is intended for bounded sets. Add a limit to your query or use the separate autocomplete view for large tables.

```blood
let query = band.objects()
query.order_by("name",false)
query.limit(100)
let field = AdminFieldSpec { name: "opening_band",kind: .Foreign,blank: true }
let control = admin.related_choices(mut db,field,query,"name",.Horizontal)?
let html = control.render("opening_band",.Text(""))
```

Choose an AdminChoiceLayout of .Select, .Vertical or .Horizontal. For static choices, use `ModelAdmin.choice_widget` with the same layout and an `AdminFieldSpec` containing the choices. Required radio groups have no empty option. Optional radio groups include "None". The regular select defaults to a dashed placeholder. Independently validate each submitted choice against the permitted queryset.

## Autocomplete

Use `AdminSite.autocomplete_widget` with a registered relation and the route list containing the named GET endpoint. Use `autocomplete_many` for a relation through an intermediate model and `autocomplete_reverse` for the reverse side of a foreign key. Configure trusted local routes. Supply the Select2 and admin assets named by `media()` in the application.

The widget uses the actor, registered target and choice restrictions to fetch selected labels. Bind with `add_to` and pass the same submitted form data to the presentation. Recheck access at write time. The [request and binding tests](../framework/admin_autocomplete_review_integration_tests.blood) exercise authenticated requests, role revocation, form validation and related controls. Browser actions such as selecting multiple results and adding a related object from a popup need separate coverage.

## Keyed forms

[AdminInlineEditor](admin-keyed-inlines.md) provides a superuser-only editor for an explicitly registered one-column parent. It supports nonstandard child keys, inherited rows, form initialization and file fields.

## Inline presentation

`AdminSite.inline_models` returns the child tables configured for a parent through `add_inline`. For custom panel snapshots, `InlinePanel.original` takes a record, a content type and a display label. It records the content type for view links and reads the raw key from the configured primary field. The label can be localized separately. Preserve the resulting panel when appending the returned row to an `InlinePage`. Record fields named `content_type` retain their original values. Use `InlinePage.fieldset_response()` for a page with numbered heading identifiers, including the final empty stacked prototype. Input names and IDs retain their prototype tokens.

## Deletion previews

`AdminSite.review_deletion` uses the existing SQLite collector and its model permissions. An optional callback taking the actor ID, table name and integer key can veto deletion for a collected object. A blocked review must stop confirmation. The returned object labels are plain text. Escape them before including them in HTML. Summary labels use simple English plurals. This API does not write or authorize a later deletion. Recheck permissions and dependencies in the save path.
