# Language, error, document and JSON views

The `briar` package exposes these views as opt-in functions. Register a route or call the relevant handler from your adapter. They do not replace the gateway's host validation, CSRF checks or default error handling.

## Switching languages

Include `LanguageView.route()` in your site's patterns. Dispatch the `set_language` name to the same configuration's `respond(req)` method. The default route is `/i18n/setlang/`. The test site in `framework/view_language_tests.blood` shows the full wiring.

```blood
let view = LanguageView {
    languages: ["en", "nl"],
    localized: [
        LocalizedRoutes { language: "en", patterns: [route("about", "/en/about/", [.Get])] },
        LocalizedRoutes { language: "nl", patterns: [route("about", "/nl/over/", [.Get])] },
    ],
}
```

Register the localized patterns in the site too. Keep route names and capture names identical between languages. A POST with `language=nl` and `next=/en/about/?tab=1` sets the `django_language` cookie and redirects to `/nl/over/?tab=1`. Submit the normal CSRF token. Configure the gateway with a trusted origin, allowed hosts and CSRF enforcement. GET and unsupported language codes leave the cookie unchanged.

Redirect checks use the request host and secure flag. An unsafe destination falls back to a safe referrer or the site root. Requests without a target that do not accept HTML get a 204. `translate_url(url, language, tables)` alone rewrites matching paths, preserving query and fragment. It does not enforce redirect policy.

Set `view.cookie` to a `ResponseCookie` to customize the name, domain, path, Max-Age, Secure, HttpOnly and SameSite attributes. This handler runs without a clock and rejects absolute expiry. Use your site's language selection policy to read the cookie on subsequent requests.

## Error pages

Register ordinary template sources on `ErrorViews.templates` and pass only messages suitable for public display.

```blood
let views = ErrorViews {}
views.templates.add("404.html", "<h1>Missing page</h1><p>{{ request_path }}</p>")
let response = views.page_not_found(req)?
```

| Handler | Default template | Context details |
| --- | --- | --- |
| `bad_request(req)` | `400.html` | Public request fields, no parser exception |
| `permission_denied(req, message)` | `403.html` | Public request fields and `exception` |
| `page_not_found(req, message)` | `404.html` | Public request fields, `exception` and percent-encoded `request_path` |
| `server_error()` | `500.html` | Empty context |
| `csrf_failure(req, rejection, options)` | `403_csrf.html` | Request context localized with `CsrfFailurePage.catalog` and `language` |

The handlers use a built-in HTML page if the default template is absent. An explicitly named alternate template must exist. Templates with request context receive a CSRF token when one was supplied. The built-in CSRF page includes the rejection detail only when `CsrfFailurePage.debug` is enabled. Keep debugging off in production. This API renders a rejection already issued by CSRF verification.

## Development documents

In an adapter with `std.sys.Fs` and `std.sys.Clock`, supply an application-owned `FileStorage` root. Keep the directory out of reach of concurrent untrusted writers. Use this only for trusted local development assets.

```blood
let docs = StaticDocuments { storage: storage, prefix: "/media/", debug: true }
let document = docs.serve("/media/site.css", if_modified_since)?
let response = document.to_http()?
```

`serve` expects the full raw path without query or fragment. For an already decoded path call `serve_decoded` instead. The prefix must begin and end with a slash. `static_routes(prefix, debug)?` builds a GET pattern for a local development prefix and leaves remote URLs alone. Both routing and serving are disabled by default. A clock-free `Site` needs an outer adapter to use this filesystem API.

The handler validates path components, rejects dotfiles and backup files, and uses the storage size and link checks. It handles Last-Modified, If-Modified-Since and recognized compression suffixes. Files are bounded in-memory snapshots. Either pass an untouched document to `to_http()` or use `next()?` to read blocks and call `close()` when done. `status_code()`, `get(header)` and `is_not_modified()` support transport decisions.

Directory listings require `show_indexes: true`. Supply a `Templates` engine as the third argument to override `static/directory_index.html` with a trusted template using `directory` and `file_list`. The built-in listing quotes link paths and escapes visible names.

## JSON responses

```blood
let encoder = DjangoJSONEncoder {}
let payload = JsonDatum.Object([("name", .Text("Málaga")), ("total", .Decimal("4.20"))])
let response = encoder.response(payload)?
```

`response` returns an `HttpResponse` with JSON content type. It requires an object by default. Pass `false` as the second argument to allow other roots and an optional third argument for status. `encode` returns text directly. Keys retain insertion order. Set `ensure_ascii: false` to preserve Unicode characters. Decimal values retain their spelling as strings. UUID, date, time, datetime and duration values use string representations. Datetimes support numeric offsets and UTC `Z`, with fractional seconds truncated to milliseconds.

Set `translator` to resolve singular lazy messages with context. Resolve plurals before encoding. The encoder rejects duplicate object keys, nonfinite floats, invalid offsets, nesting beyond depth 64 and encoded output over 8 MiB. Apply ordinary input limits before constructing values.

## Verification

Run the following inside `framework` with the frozen dependencies.

```sh
blood test --frozen --engine native view_documents_tests.blood view_errors_tests.blood view_language_tests.blood view_json_tests.blood
```

The 49 named Django 5.2.20 ports cover static helpers and documents, error and CSRF pages, language and non-ASCII redirects, and JSON responses and serialization. Five more native checks exercise boundaries. The document tests use embedded media and a deterministic in-memory filesystem. Python-only mock and object-identity checks are outside this group.
