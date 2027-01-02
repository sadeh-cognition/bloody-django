# Concurrent ASGI requests

`AsgiServer.serve` handles one HTTP scope on an `AsgiSocket`. This is a typed, in-process interface for a Blood transport adapter. It does not open a listening socket or run Python applications.

Use the native `std.tasks.PoolTasks` service with an implementation of `GatewayApplication` and either `AsgiDefaults` or a custom `AsgiContext`. Start `serve` on a scoped worker. From the transport, call `send_input` for each `http.request` frame and `receive_output` to drain response events. Mark all request frames except the last with `more_body: true`. Read until an `http.response.body` event has `more_body: false`. A timeout means that no event arrived during that interval. Observe the worker's `AsgiRun` to distinguish errors from a completed request.

The queues hold four incoming and two outgoing events, so the sender can block while the receiver catches up. Call `wait_backpressure(timeout_ns)` to detect the first time the outbound queue fills and a response writer has to wait. The default inbound frame limit and total request limit are each 1 MiB. `AsgiInput` buffers the body before dispatch. The existing request handler and middleware create the response, and `AsgiResponse` pulls one event at a time. Limit individual response chunk sizes in the application.

On client disconnect or transport failure, call `disconnect()` or send `http.disconnect`. Closing the input wakes the listener, which races the response worker. Cancellable tasks such as `std.tasks.sleep` stop at a cancellation point. A synchronous callback may run to completion. The handler joins it before freeing the request. Previously queued output can still be drained. Always disconnect before abandoning a blocked producer, join the worker, then call `AsgiSocket.release(move socket)`. Each socket is single-use.

## Lifecycle hooks

The application can supply a typed `AsgiContext`. Its `signals()` returns separate `started` and `finished` dispatchers, both called on the request coordinator. They receive the configured handler name as sender. The result carries application observations and receiver replies. Use `validate` to reject a parsed request, `middleware` to build the callback list, and `release` for response cleanup after the transport has accepted or stopped consuming the response.

The view and stream producer may run on different workers from the coordinator. Keep worker-specific resources in the callbacks that own them. The scoped tasks use the Blood runtime's shared pool, without a dedicated per-request executor. Plan for cancellation and time limits in application code. A caller cannot safely preempt arbitrary synchronous work.
