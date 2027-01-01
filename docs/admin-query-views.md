# Admin list and database options

These opt-in handlers use registered models. Mount each handler on its corresponding route behind the ordinary CSRF, host and session middleware.

## List queries

Use `AdminSite.query_view` for a change list that needs query tracing, through-table filters or a custom primary key. This handler requires an active staff superuser. Pass a request-local `DatabaseWrapper` to record statements. The [count test](../framework/admin_search_review_count_tests.blood) checks a request with two people, a name search with and without results and a gender filter. Each reads the session and user, calculates two counts and fetches one page. Other configurations can use additional statements. The wrapper only records statements that run through it.

~~~blood
let conn = DatabaseWrapper.sqlite("default",true)
let view = AdminQueryView { model: person }
let result = site.query_view(view,request,mut db,mut conn)?
~~~

For a custom key, the table must also have a unique integer `id` for internal record references. Use immutable, non-null, unique keys. A reverse collection uses a second page-scoped query to avoid multiplying result rows. See the [editing tests](../framework/admin_search_review_edit_tests.blood) for scoped POST requests and the [filter examples](../framework/admin_search_review_tests.blood) for multi-table inheritance.

## Projected rows

Use `AdminPortal.query_admin` with `AdminQueryPolicy` for a scoped integer primary key and a projection. The only and defer options apply to detail and saved-row reads. Display callbacks receive the id and configured form fields. Keep all scope and field callbacks in trusted application code. The ordinary portal handles index, list and history requests. See [the projection tests](../framework/admin_multidb_custom_tests.blood).

## Multiple databases

`AdminPortal.routed_listing` selects a database using `RoutingSession`. The actor, sessions, audited model and history must be on the selected database. Writes run inside a transaction. A read can inherit an existing transaction. For a link to a public page, `routed_shortcut` can read the content type and target row through separate aliases. Supply a trusted site domain. The [routing tests](../framework/admin_multidb_tests.blood) use isolated SQLite databases. These checks do not establish atomic commits across connections.
