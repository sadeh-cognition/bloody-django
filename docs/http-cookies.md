# HTTP cookies

Use `parse_cookie(raw)` for a Django-style dictionary of an incoming Cookie header. The map retains the last value for each name, including unnamed chunks. The parser splits at every semicolon, splits a chunk at its first equals sign, trims whitespace and decodes quoted values with backslash and octal escapes. This intentionally tolerates malformed browser input. Enforce request header limits at the server. Use the existing session and signed-cookie APIs for authentication. This parser does not replace them.

## Building a response

```blood
let cookies = ResponseCookies.new()
let item = ResponseCookie.new("theme","night")
item.max_age = .Some(3600)
item.same_site = "Lax"
item.secure = true
item.http_only = true
cookies.set_cookie(move item)?
cookies.delete_cookie("old_theme")?
let response = cookies.apply(http.Response.empty(204))?
```

The example requires `std.sys.Clock` and propagates `ResponseCookieError`. A jar retains one entry per name. Setting a new value replaces its previous attributes, including deletion markers. `get(name)` returns a copy. `set_http_only(name)` updates a stored entry. `apply` appends independent Set-Cookie fields and preserves preexisting response headers. Apply the jar once. Use `CookieScope { path, domain, same_site }` as a second argument to `delete_cookie` when the original path or domain was customized.

* `ResponseCookie.max_age` is an optional number of seconds. `set_seconds` truncates a finite fractional value. `set_duration` accepts a Blood duration. `set_cookie_at` accepts an explicit clock for deterministic expiry calculations.
* For an absolute deadline use `until: .Some(zoned_datetime)`. Naive datetimes use UTC. As in Django, expiration is adjusted by one second to account for fractional loss. Do not combine this option with max-age. The `expires` string accepts a canonical HTTP date. Dates must fit Blood's nanosecond timestamp range.
* `SameSite=None`, `__Secure-` and `__Host-` imply Secure. Host-prefixed cookies require the root path and no domain. Validate your own deployment domain, path and SameSite policy. No permissive domain matching is inferred from requests.
* `load` imports a single Set-Cookie field value without its header name. `load_pairs` imports name/value pairs atomically. `output` renders complete header lines for inspection. Never log cookie values that contain sensitive information.

The jar allows up to 64 names and 4096 bytes per serialized field value. It rejects invalid names, control-character injection, invalid paths or domains, unsupported attributes and repeated attributes. Octal quoting preserves commas, semicolons and Latin-1 characters. Use ASCII values for interoperability across user agents. This is a response builder, not a browser cookie store. Python pickle compatibility is outside its scope.

Run `blood test --frozen --engine native http_cookie_tests.blood http_cookie_response_tests.blood` from `framework/`.
