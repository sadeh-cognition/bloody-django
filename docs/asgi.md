# ASGI HTTP adapter

`AsgiInput.receive()` accepts individual HTTP messages. It buffers up to
`max_bytes` (1 MiB by default) regardless of Content-Length. A disconnect
discards the partial buffer. `AsgiScope.request()` provides a seekable
`RequestBody` and applies the raw-body budget on access. The aggregate
multipart field budget excludes file contents.

For private temporary files, call `AsgiScope.multipart()` with a private
directory and close the returned form on every exit. The parser can write
validated binary parts directly from slices of the bounded input. Encoded
parts also require a decoding buffer. The storage tests use Blood's filesystem
service with its in-memory test provider.

`RequestHandler.asgi()` dispatches a complete HTTP request to a configured
gateway. It parses forms eagerly into the ordinary in-memory `WebRequest`.
Use the separate multipart API above for temporary-file storage. Pull
`AsgiResponse.next()` to send headers and one body event at a time. Feed
disconnects into the same input and always close an abandoned reply. Task
views use the configured Blood task pool. Tests control delivery by asking
for the next chunk and can disconnect between chunks.

## Limits

This is a typed transport adapter. Deployments still need an HTTP server,
host validation, trusted proxy configuration, body and header limits, and
timeouts. The adapter does not provide an ASGI server or a Python event loop.
It cannot interrupt a running synchronous view, emulate Python thread-local
signal contexts, or guarantee Python cancellation timing. File responses,
cancellation races and lifecycle cases remain open in the method inventory.
