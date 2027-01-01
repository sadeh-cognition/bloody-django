# Dispatching requests

`GatewayRequest.get(target,root,forced)` builds a request with the original path and the route-relative path. A forced mount overrides the root. `handler_script_name` handles SCRIPT_URL and PATH_INFO. `handler_query_string` and `handler_cookies` take the raw bytes from the transport.

Construct a `RequestHandler` with exact route paths, application view names and a middleware chain. Implement the shareable `GatewayApplication` service to resolve view names and stream handles. A route marked `task` uses a joined Blood task. A handler configured for asynchronous consumption also schedules ordinary views. The API adapts selected request behaviors to Blood tasks. It does not host Python WSGI or ASGI applications.

The lifecycle callback receives `started` at dispatch and `finished` on completion. For a stream, call `content()` to collect the response or `close()` if the consumer stops early. A mismatched producer and consumer mode sets a warning when the stream is read. Materialization defaults to 8 MiB and allows up to 65,536 chunks. Supply a smaller byte limit when appropriate. Keep stream handles specific to a request and release their resources on completion. This adapter does not provide network backpressure.

## Database-backed views

`RequestTransaction.dispatch` runs the view between the request and response middleware phases. With `atomic_requests` enabled, a raised failure rolls back the view's changes. Use `non_atomic_aliases` to opt out for named databases. A task view cannot run inside a request transaction. Each database connection remains owned by its caller.

See [request and streaming fixtures](../framework/handler_gateway_tests.blood) and [transaction examples](../framework/handler_transaction_tests.blood).
