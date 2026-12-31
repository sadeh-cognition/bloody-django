# Building HTTP responses

Use `HttpResponse` for a buffered reply with editable headers and binary or text content. Call `to_http()` once to return the result from a Briar view. Construction and writes can fail with `ResponseError`.

```blood
let reply = HttpResponse.new("Report\n",200,"text/plain; charset=utf-8")?
reply.set_header("Cache-Control","private, no-store")?
reply.write("Updated\n")?
let answer = reply.to_http()
```

- Header lookup, replacement, deletion and defaults are case-insensitive. The server owns HTTP framing. The builder rejects framing headers and embedded line breaks. Use [ResponseCookies](http-cookies.md) on the transport response to append multiple independent cookies.
- The byte position returned by `tell()` includes every byte written. `set_bytes` preserves arbitrary bytes. `write` and `set_content` encode strings using the configured charset. The supported encodings are UTF-8 and ISO-8859-1. Reading `text()` decodes the current body. Closing a response prevents further writes.
- `serialize_headers()` provides a Latin-1 header block for inspection. Values outside that repertoire use UTF-8 MIME encoded words. The HTTP transport receives ASCII encoded words for all non-ASCII values. It supplies its own status line, framing and default content type. A custom reason phrase only affects the builder.
- `HttpResponse.json(value)?` accepts a Blood JSON-serializable object. Use `HttpResponse.json(value,false)?` for a list or scalar. `not_modified()` creates a bodyless 304. `not_allowed(["GET","HEAD"])?` creates a 405 with an Allow header.
- `HttpResponse.redirect("/account/",RedirectOptions { preserve_request: true })?` uses status 307. Set `permanent` for 301 or 308. Locations are percent-encoded. Supply a trusted destination. Scheme and syntax checks alone permit external hosts. For user-controlled return URLs use `url_has_allowed_host_and_scheme` with the application's host allowlist or use the stricter local `redirect_to` helper.

This API buffers content in memory. Put an application limit on dynamically generated output.
