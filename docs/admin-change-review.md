# Admin changelist queries and result tables

Use these APIs in a custom GET view after authentication. They work with an existing `AdminSite`, SQLite database and registered models. The built-in admin routes retain their existing layouts and POST handlers.

## Query and render a page

Pass the authenticated user and a base queryset restricted to the rows this viewer may access. Use application-owned metadata for columns and callbacks. For an article with a nullable foreign key named `author` to a registered model, this renders the author’s name without dropping unassigned articles.

```blood
let options = ModelAdmin {
    list_display: ["title", "author__name"],
    search_fields: ["title"],
    list_per_page: 25,
}
let spec = AdminResultSpec {
    review: AdminModelReview.new(article, options),
    actions: false,
}
let grid = site.result_grid(mut db, actor, scope, spec, req.query)? ?? return http.Response.status(403)
let template = AdminListTemplate.compile("{% load admin_list %}{% result_list cl %}")?
let html = template.render(Context.new(), [], [], [("cl", grid.markup.clone())])?
```

The example assumes a handler that propagates `bsqlite.Error` and `AdminListTagError`. The site must pass its existing configuration checks. The grid verifies active staff status, the exact base model, and view access to every joined model. A denial returns `None`. Use a database-side scope before pagination. Related columns require independent model-level access. Applications needing additional row restrictions on the joined models should omit those columns.

The page query uses left joins for forward foreign keys, including nested lookups. Sorting happens before applying the page limit. `o` uses zero-based display indexes, with a minus for descending order. `p` selects a one-based page. `q` uses the ordinary admin search rules. The header metadata in `ordering_columns` accounts for a visible action column. `AdminResultOrder.expression()` accepts plain fields and Upper expressions. Pass actual enforced unique keys in `spec.constraints` to avoid redundant primary-key ordering. An expression, partial constraint, nullable key or implicitly ordered relation alone cannot establish a total order.

The `get_list_display`, `links_for`, `filters_for`, `search_for` and `select_for` hooks resolve per viewer. `preselected` preserves explicit eager paths ahead of those supplied by the admin. Read projected values from `grid.rows` by name, such as `author__name`. The grid can also carry computed `FormValue` columns, localized dates, site, model and field empty labels, URL widgets and media file names. `object_html` is an explicit trusted renderer. Checkbox labels always use plain escaped text. Treat `grid.rows` as private application data since it includes undisplayed columns too.

Links follow Django’s `/admin/<app>/<lowercase-model>/<id>/change/` convention. Mount corresponding URLs in the custom view. Editable cells currently render text inputs and hidden integer keys. The grid supplies markup only. Configure the receiving form, CSRF protections, validation and change handler separately. Use `actions: false` when no action form is present.

## Filter on a relationship

Use `AdminSite.related_results()` to produce an unsliced queryset that can also serve as the base for a grid. For an explicitly declared `ManyToMany` from groups to musicians, the same path can filter concerts via their group. Both models and the concert model must be registered.

```blood
let filter = AdminRelationScope {
    path: "group__members",
    local: "group",
    target: musician.clone(),
    through: .Some(members.clone()),
    search: "name",
}
let result = site.related_results(mut db, actor, concerts, filter, req.query)? ?? return http.Response.status(403)
let filtered = result.queryset()
```

Here `group__members=42` selects the musician ID, while `q=vox` applies case-insensitive containment on the musician’s name. `aliases` registers named lookup operators restricted to a field type. For reverse foreign keys, replace `through` and `local` with `reverse_key` and set `filter_column` to select by another field. The scope handles one declared path at a time. Other parameters, including unrelated admin filters, must be applied separately. Only active multivalued paths add DISTINCT. A bound IN subquery keeps duplicate matches from multiplying the outer rows.

`result.delete(site, mut db, actor)` requires an active relationship filter, the original actor, and a fresh delete permission check. This low-level database operation bypasses the admin’s confirmation, change log and signals. Only call it from an authorized, CSRF-protected write workflow after confirming the precise selection. Ordinary list presentation needs no write permission. Use `AdminChangeList.toolbar()` with the same callable filters passed to `filtered_change_list()` to render a clear-filters link while preserving unrelated query arguments.

## Calendar and log tags

Set `date_hierarchy` and the corresponding date or datetime field kind on `AdminModelReview`. Call `date_bounds(params, zone)` for a half-open date interval. The two local midnights resolve independently across daylight saving transitions. Apply `bounds.restrict(scope)` to a direct ISO date text column or `bounds.restrict(scope, true)` to UTC timestamps stored as `YYYY-MM-DDTHH:MM:SSZ`. The caller decides how to handle invalid lookup parameters.

`AdminListTemplate.compile()` also supports `{% load log %}{% get_admin_log 10 as recent for_user editor %}` in a template preamble. Supply an authorized, newest-first list of `AdminLogEntry` records to `render()`. A named `AdminLogIdentity` maps a user record and its primary-key field to a numeric log owner. Omitting `for_user` retains all supplied entries up to the limit. The adapter processes these assignments before the regular template engine handles loops and filters. It intentionally does not implement a general Django template-library loader.
