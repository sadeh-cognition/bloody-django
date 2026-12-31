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

## One-pass responses and files

Use `StreamingHttpResponse.new(["first","second"])?` for text chunks, or `StreamingHttpResponse.generated(producer)?` for a function taking a zero-based chunk number and returning `Option<Vec<u8>>`. Each call to `next()` pulls one chunk. Returning `.None` ends the stream. `wrap` registers a transformation on each remaining chunk. `replace` resets the cursor and transformations. `set_file` takes ownership of a `ContentFile`. Close the stream to close all assigned files.

The standard `Site` transport still takes a buffered reply. Call `to_http(max_bytes,max_chunks)?` on a fresh stream to convert it. The defaults are 8 MiB and 65,536 chunks. Oversized responses fail instead of returning a truncated body. The producer must bound the size of one chunk. The iterator provides lazy application reads. Network streaming, backpressure and asynchronous generators remain open work.

```blood
let download = FileResponse.new(
    ContentFile.new("team,points\nAway,1\n")?,
    FileReplyOptions { attachment: true, filename: "standings.csv" }
)?
let answer = download.to_http()?
```

`FileResponse.new` starts at the file's current cursor. `FileResponse.open` snapshots a trusted regular file at a given offset. The entire input file must fit the configured limit, including any skipped bytes. `from_reader` takes a borrowed `ReplyReader` and buffers the remaining input. The caller closes that reader. Each response records its original remaining byte length for inspection. Use `next()?` to read blocks, or `to_http()?` for a fresh response. The transport calculates its own length.

For a finite pipe, use `FileResponse.from_stream_fd(move fd,options,limit)?`. It closes the descriptor even on error, caps buffered data at the specified byte limit (8 MiB by default) and leaves Content-Length unset on the file response. The HTTP transport can determine the size after buffering. Reads can block on a live producer. Arrange for the writer to finish before reading. This method has no timeout.

The filename is display metadata. Supply a trusted filename and media type. For user uploads, use the [private upload controls](uploads.md) and choose an attachment with an explicit safe type. The built-in type table covers common extensions. Compressed tar archives are served as compressed files without an extra Content-Encoding header.
