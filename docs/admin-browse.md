# Authenticated admin change lists

Use `AdminPortal.browse` for the GET or HEAD route of a registered model. Pass the original request, a live SQLite connection and the unsliced queryset that the caller may see. The portal resolves the model from the request and checks the staff session and model permissions before evaluating the query. The auth user table is excluded. Mount write handlers separately behind CSRF and permission checks.

```blood
let scope = article.objects()
scope.filter("section",.Eq,"1")
let spec = AdminBrowseSpec {
    columns: [
        AdminBrowseColumn { name: "title" },
        AdminBrowseColumn { name: "published",boolean: .Some(true) },
    ],
    sortable_by: .Some(["title"]),
}
let result = portal.browse(req,mut db,scope,spec)?
```

Return `result.page.response` to the client. A successful result exposes the selected page of records, its ordering indicators and the filtered total. These records include every field of the model. Keep the records server-side. Choose scopes and fields in application code. A filter menu can expose labels from related models the user can view.

* Use `ModelAdmin.list_display` and `list_filter` for stored fields. Override `columns` for computed fields. A `compute` callback accepts a record and Unix timestamp and returns a typed value or a rendering error. A `render` callback returns `HtmlValue`. Only flag HTML safe after escaping interpolated data. The `boolean` and `empty_value` options are mutually exclusive.
* Give a computed column an explicit `AdminResultOrder` to make it sortable. It supports a column, uppercase comparison, reversed order, null placement and a whole-day offset for SQLite date strings. The `o` query parameter selects rendered column positions, including any action checkbox. The optional `get_sortable_by` callback overrides `sortable_by`.
* Grouped `WidgetChoice` labels apply to cells and list filters. Define `relations` for approved relation lookups, `limit_choices_to` for foreign-key menu predicates and `presentation.show_facets` for the counts switch. Menu limits control suggestions only. Enforce row visibility in the base queryset.
* Set `AdminPortalModel.date_hierarchy` to an integer UTC Unix-seconds field or one forward relationship and field, such as `question__expires`. Set `spec.zone` to the desired time zone, defaulting to UTC. The bounded calendar supports 512 distinct timestamps per filtered scope. A larger scope raises a resource limit error.
* The default change link uses the numeric record ID. A non-null unique `key_field` can link to an application handler for an alternate key. Set `change_url` to false for an unlinked list.

This API handles read-only lists. Action controls represent available actions and affect column positions. Bulk submission, custom URL resolution for alternate keys, inline editing and arbitrary SQL expressions require separate application support. The tests exercise a customized submit-line fragment for the change form delete link.

## Login and permissions

Mount `AdminPortal.account` on the site's login and logout routes behind the same host and CSRF checks used by `AuthViews.dispatch`. Keep `AdminPortal.read` for read-only pages. Use `AdminPortal.guard` to protect another view at a local path. It returns a redirect or an error response when access is denied. Account creation, per-object authorization and validation of writes remain the responsibility of the selected handler.

The default policy requires an active staff account. A site may explicitly set `entry_permission` to admit active users holding a designated permission. Site admission leaves individual model grants in effect. The portal checks the current database record on every visit and rechecks the verified credential before opening a session. The optional model callback `module_visible` controls the module listing.
