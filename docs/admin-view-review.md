# Read-only admin pages

`AdminPortal` serves an authenticated HTML interface for explicitly registered SQLite models. It builds on `AdminSite`, the result grid, the database session store, and `TemplateResponse`. You can mount it alongside the generated administration views. It does not replace the default routes.

See [optional admin handlers](admin-handlers.md) for staff links, text shortcuts, form assets, user and group editing, related saves and nested deletion.

## Register models

Keep the database table separate from the human-readable name. A model can live under a different app or use a localized plural label. All configuration is application-owned.

```blood
let portal = AdminPortal.new("/staff/", "staff")?
portal.site_header = "Editorial office"
portal.site_title = "Publishing"
let article = Model { table: "article", fields: [
    Field { name: "title", kind: .Text, max_length: 200 },
] }
portal.register(AdminPortalModel {
    model: article.clone(),
    app_label: "news",
    app_title: "News",
    object_name: "Article",
    options: ModelAdmin {
        list_display: ["title"],
        object_label: "title",
        search_fields: ["title"],
    },
})?
```

Include the article, authentication and session tables in your migrations. Install the admin log before exposing object history. In a request handler holding the database connection, dispatch an incoming GET using the original request, including its session cookie.

```blood
let result = portal.read(req, mut db)?
return result.response
```

Registration can raise `AdminError`. Reads require filesystem and clock effects and can propagate `bsqlite.Error`. The response contains HTTP status, rendered HTML and cache headers. For rendered pages, `result.template` holds the corresponding template response. `result.context` gives the typed application list, model permissions, titles, and submit-row flags. Treat the context as private application data.

The example exposes the index at `/staff/`, the app page at `/staff/news/`, and the article list at `/staff/news/article/`. The add page ends in `add/`. Object paths use `<id>/change/`, `<id>/delete/` and `<id>/history/`. A legacy bare object path redirects to the change page. Use `portal.app_url()`, `portal.model_url()` and `portal.resolve()` with the same mount point. App names and model names support Unicode. Change and history views require integer object IDs.

## Permissions and navigation

The portal resolves the active staff account from the database on each request. It checks model permissions before displaying links, reading objects or following an inline link. A view-only user gets read-only fields. Model permissions apply to the entire model. Do not mount a model that needs additional row-level or field-level policies without first implementing those restrictions in your own handler. Explicitly exclude sensitive fields. The built-in account model automatically excludes its password column from the form.

`each_context()` exposes only the permitted apps and models. The sidebar is omitted on the index and login page. Set `enable_nav_sidebar` to false for other pages or `request_context` to false to omit current-page indicators. A configured `script_name` changes the default site link. A custom local `site_url` takes precedence. Set `reverse_models` to reverse the default alphabetical order.

For a “View on site” link, define a unique `content_type` identifier and an `absolute_url` callback returning a local path. Set `view_on_site` to `.Hidden` or `.Custom(callback)` to override the default link. Inline links use a registered target table, the target’s foreign key to the parent and their own display policy. A custom URL receives a `Record` containing the object fields. The public-link helper accepts non-integer URL components, while object retrieval uses the normal integer primary key.

## Custom rendering

`portal.flags` holds boolean context values, including `show_save`, `show_save_and_add_another`, `show_save_and_continue` and `show_delete`. Save-as-new requires add permission. The portal determines button availability from permissions and popup status before rendering the submit row.

`portal.fragments` takes pairs of template paths and source strings from trusted application code. The loader tries the most specific match first.

1. `admin/<app>/<lowercase-model>/<fragment>.html`
2. `admin/<app>/<fragment>.html`
3. `admin/<fragment>.html`

Supported names include `submit_line`, `change_form_object_tools`, `prepopulated_fields_js`, `change_list_object_tools`, `change_list_results`, `search_form`, `date_hierarchy`, `actions` and `pagination`. The list component receives the escaped result table as `results` and an integer `result_count`. Configure hierarchy and search metadata to enable the respective override slots. Use `AdminModelReview.date_bounds()` in the query layer for calendar filtering. The slot itself does not change the query. `extra_context` and `flags` provide application template variables. The JavaScript catalog uses `catalog` and explicit `js_messages` for singular translations and supplies locale formats.

## Write handling

The dispatcher accepts GET and HEAD. It returns 405 for POST, including login, logout, edit, deletion and password submissions. Mount separate handlers behind the normal CSRF, authentication and permission checks before exposing these forms to staff. Supply the original CSRF middleware request so the portal can render tokens and return the cookie. The portal's action registry keeps disabled actions available for lookup. This is separate from permission-filtered actions for a viewer. The dispatcher does not execute bulk operations.
