# Mounted admin read routes

`AdminMount.read` handles GET and HEAD requests before dispatching to an
`AdminSite`. A mounting application should forward requests under its prefix,
including unresolved ones, and let the mount handle slash redirects. The
[client tests](../framework/admin_mount_tests.blood) show a Site implementation
with a temporary SQLite database, real sessions and a registered model.

Use `AdminMount { root: "/staff/" }` with `AdminSite.new("library")` to
expose a registered `books` table at `/staff/library/books/`. The login
screen is at `/staff/login/`. The site checks view or change permissions
for a model list. A staff session alone does not grant those permissions.

- `Respond` carries the response for login, index, list, denial, missing
  route or canonical redirect.
- `Protected` carries a matched custom route or object path after the active
  staff check. The application must enforce any additional object permissions
  before returning data.
- `External` identifies an explicitly registered public route. Keep privileged
  endpoints out of this list.

The final catch-all defaults to enabled. Anonymous and nonstaff users get
the login redirect even for unknown paths under the mount. The encoded
`next` parameter preserves the original path and query. Staff receive a
404 unless appending a slash reaches a valid route. Disable
`final_catch_all_view` to allow ordinary slash handling on unknown paths.
`no_append_models` names model tables exempt from automatic slash redirects.
`force_script_name` overrides `script_name` for generated redirect locations.
Use a trusted root-relative script prefix.

This read router is opt-in. The built-in Polls application still uses
`admin_patterns`. Its editor, login submissions, static navigation links
and write routes continue to use their existing paths. The mount does not
rewrite HTML or handle POST requests.
