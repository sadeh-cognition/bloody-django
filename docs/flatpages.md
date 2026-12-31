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

## Site-specific pages and redirect middleware

Use [PublishedPages](../framework/flatpages_sites.blood) for per-site records, login protection, custom templates or a fallback after an application returns 404. This opt-in layer keeps separate tables so a legacy public handler cannot accidentally expose a restricted page. Include both models from `publication_models()` in your migration snapshot. Add `auth_models()` for session support. Existing public rows stay in their original tables. Republish them explicitly for each site where needed.

```blood
let config = briar.FlatpageConfig { site_id: 1, mount: "/pages/", append_slash: true }
let terms = briar.FlatPage { url: "/terms/", title: "Terms", content: "Updated today." }
let _ = terms.save(mut db, config.site_id)?
let former = briar.Redirect { old_path: "/terms-old/", new_path: "/pages/terms/" }
let _ = former.save(mut db, config.site_id)?
```

Wrap the application's site provider with `provide { briar.PublishedPages(file.clone(), config.clone()) }` around the gateway or test client. The layer opens the on-disk database only after an application miss. A live application route wins. After a 404, it checks aliases, the mount, the unprefixed page when `fallback` is enabled, then the redirect table when `redirects` is enabled. Both switches default to true. A complete miss preserves the application's original response. Use a separate configured positive site ID per trusted site. The layer does not infer a site from Host.

- Store decoded page paths. An optional trailing slash redirect is issued only when the page exists. Redirect sources include the query string, normalized with QueryDict. For example, `?foo` and `?foo=` are equivalent. Local redirect destinations follow the same safety checks as the single-site handler. Override `redirect_status` or `gone_status` to replace 301 or 410.
- For restricted pages set `registration_required: true` and register a login handler at `login_url`. The default is `/accounts/login/`. The handler receives a local `next` parameter. Requests with a valid active session receive a private, non-cacheable response.
- Supply named template sources as `templates: [("flatpages/default.html", source)]` and select a per-page override with `template_name`. A missing override falls back to the default. The keys `flatpage.title`, `flatpage.content` and `flatpage.url` are escaped. Only set `trusted_html: true` if every page editor can be trusted to author HTML. This marks content safe without running it as template code.
- Bind submitted fields with `flatpage_form(mut db, config, domain, pairs, instance_id)`. Render the returned form and call `save_flatpage_form(mut db, config, form, instance_id)` on valid input after checking editor permissions. Omit the row ID when adding. Each row belongs to one site. The editor enforces site, URL and uniqueness checks. There is no shared many-to-many page or automatic admin registration.
- Use `page.absolute_url(config, "/script/")` for mounted links or `flatpage_sitemap(mut db, config, "https://example.com")?.response()?` for a public-only sitemap.
- The middleware accepts GET, HEAD and CSRF-checked POST. The gateway checks CSRF before looking up a page, so an unmatched POST without a token also returns 403.

### Navigation

`render_flatpage_template(mut db, site_id, source, ctx, principals)` accepts the following tag preamble before the ordinary template body.

```django
{% load flatpages %}
{% get_flatpages '/guides/' for reader as links %}
{% for page in links %}{{ page.title }}{% endfor %}
```

Pass a trusted list such as `[("reader", user)]` from the view. Omitting `for reader` or passing an anonymous principal lists public pages only. The optional prefix can be a context variable. The adapter handles declarations at the start of the source, outside loops and conditionals. For direct queries use `get_flatpages(mut db, site_id, prefix, authenticated)`, deriving visibility from the authenticated session.

Run `blood test --frozen --engine native flatpages_*.blood` for both publication modes.
