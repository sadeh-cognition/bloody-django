# Flat pages and local redirects

Use the [optional page and redirect models](../framework/flatpages.blood) to publish plain text or retire old URLs on a single site. Each table uses a unique, case-sensitive path. All hosts served by the site share the same entries.

## Installation

1. Add `briar.flatpage_model()` and `briar.redirect_model()` to the next complete migration snapshot and apply it. Include `briar.auth_models()` if you use the admin.
2. Register any application and admin routes first. Call `briar.flatpage_patterns(mut routes)` last in `Site.patterns()`. It matches `/` and every remaining path, so a missing slash will reach this handler even when `append_slash` is enabled.
3. In `Site.respond()`, dispatch the explicit routes as usual. For `flatpages:root` and `flatpages:page`, return `briar.flatpage_or_redirect(req, mut db) ?? http.Response.status(500)`. The database must contain both tables. To install just one, migrate its model and use `briar.flatpage_view` or `briar.redirect_view` instead.
4. To let editors manage entries, include the models in the list passed to `briar.admin_view`. The two admin URLs are `/admin/flatpages_flatpage/` and `/admin/redirects_redirect/`. The usual staff and model permissions apply.

## Publishing

With a migrated database, run the following once to create three entries. Each helper returns the new row ID.

```blood
let _ = briar.create_flatpage(mut db, "/terms/", "Terms & conditions", "Read carefully.\nThank you.")?
let _ = briar.create_redirect(mut db, "/old-terms/", "/terms/?from=archive")?
let _ = briar.create_redirect(mut db, "/withdrawn/", "")?
```

| Request | Result |
| --- | --- |
| `GET /terms/?lang=en` | 200 with escaped title and content. Line breaks become `<br>`. |
| `GET /terms` | 404. The trailing slash matters. |
| `GET /old-terms/?other=1` | 301 to `/terms/?from=archive`. Only the destination's query is used. |
| `GET /withdrawn/` | 410 with no redirect. Leave the admin destination blank for this behavior. |

The combined view checks pages first, then redirects on a miss. It accepts GET and HEAD. A 404 from an explicit application route stays a 404. Pages are public, and their content is never interpreted as HTML or template source.

## URL rules

Store decoded paths such as `/café/`. Paths begin with a single slash, have a 2,048-byte limit and exclude query strings, fragments, percent signs, backslashes, consecutive slashes and dot segments. The gateway decodes the request path once before lookup.

Redirect destinations may include an encoded path and a query string. The helper checks the raw and decoded URL, rejects external destinations and direct self-redirects, and returns `bsqlite.Error.Usage` for invalid input. Generic admin forms and direct ORM writes can bypass the helpers. The view rechecks the destination before sending a redirect and returns 404 for an invalid stored value. Avoid cycles across multiple rows.

Run `blood test --frozen --engine native flatpages_tests.blood` from `framework/` for a [working site with admin, migrations and TestClient tests](../framework/flatpages_tests.blood).
