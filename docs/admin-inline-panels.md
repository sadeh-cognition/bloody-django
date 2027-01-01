# Stacked and tabular inline panels

An application can render several child sections for a registered parent with `AdminSite.inline_page`. The caller supplies the authenticated staff user from the current request, a SQLite connection, and trusted display definitions. Use `.None` for an add page or `.Some(id)` for a saved parent.

```blood
let lines = InlinePanel {
    model: order_line.clone(),
    options: InlineAdmin { fk_name: "order_id" },
    layout: .Tabular,
    columns: [
        InlineColumn { name: "description",limit: 100 },
        InlineColumn { name: "quantity",number: true },
    ],
    show_change_link: true,
}
let page = site.inline_page(mut db,user,order,.Some(order_id),[lines])?
let markup = page.html()
```

The loader checks the parent registration, staff status, permissions, and parent row. Change access also grants view access. A user who can add children without viewing them receives only blank rows. A view-only parent cannot edit any child. Set `through` only on an automatic many-to-many intermediary. Its edit controls require change permission on the target model. Explicit many-to-many models use their own permissions.

Declare the fields to expose in `columns`. By default all model fields except the parent foreign key appear. A hidden widget is still present in the page source. An application must omit private fields entirely. Use `show` for a read-only value computed from the current row. The renderer escapes its result as text.

Use `InlinePage.append` for already authorized, parent-scoped rows, including records with custom string primary keys. Supply `InlineAccess` from trusted permission checks. The optional POST data binds values for display, runs the row's custom validation callback and shows non-field errors. The caller must pass the same ordered snapshot used when rendering the form. Limits come from the server and each section supports at most 2,000 rows. `InlinePage.parent` renders named parent fieldsets. Its inline counterpart is `InlinePanel.groups`.

## Saving and client-side behavior

The panel API renders markup and management fields. It performs no writes. The existing `AdminSite.add_inline` and `AdminSite.view` editor remains the supported save path with its own management, snapshot and CSRF checks. Custom views need to validate permissions, ownership, field values, CSRF, and optimistic concurrency again before saving. A preview is insufficient authorization for a write.

Provide the static media assets named by the panel and application through the host's static-file service. The standalone renderer does not ship Django's JavaScript or provide a client-side row editor. Change links follow Briar's numeric administration routes. Optional content-type links require the application to provide its own redirect endpoint.

## Field selection and lookup checks

`InlineFormRecipe.build` produces an editable `Form`, widget controls, field names and fieldsets. For custom forms, explicit call-time exclusions take precedence over a dynamic exclusion callback, static admin exclusions and model form metadata. Read-only fields are omitted from editable controls. Setting `foreign_key` adds management fields and prevents the parent field from being edited as ordinary text. Parent identifiers must still be verified server-side. File, image and many-to-many widgets require specialized forms.

`ModelAdmin.lookup_allowed` accepts a graph of `AdminLookupNode` definitions for primary keys, reverse relations and target fields. Include each model that a lookup may traverse. Use the resulting decision before separately parsing and validating operators and values. The check allows unknown local transforms according to Django's policy. Do not interpolate a lookup path or value into SQL.
