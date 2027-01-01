# Request logging and administrator alerts

Use a `Logger` owned by the caller for one request or a short batch. Its bounded record buffer and mail outbox are explicit. It does not configure process-wide handlers, write to the console or send SMTP on its own.

## Recording an existing response

```blood
priv fn record_result(req: WebRequest, move result: http.Response, mut logger: Logger)
    -> LogResponse needs { std.sys.Random, std.sys.Clock } fails { LoggingError } {
    logger.finish_request(req,.Ok(move result))?
}
```

`finish_request()` leaves ordinary successes and redirects quiet. It records a warning for 4xx responses and an error for 5xx responses. Pass `.Err(.PermissionDenied)`, `.Err(.NotFound)`, `.Err(.MultiPartParserError)` or `.Err(.Uncaught(diagnostic))` to produce the HTTP status and the matching diagnostic together. Suspicious operations and disallowed hosts generate one error on the corresponding `django.security.*` channel with a 400 response.

To record an arbitrary status or override the level, wrap the response once and keep that same wrapper through middleware.

```blood
let logger = Logger { minimum: .Debug, format: .Named }
let reply = LogResponse.new(http.Response.empty(418))
let request = LogRequest.snapshot(req)
logger.log_response(mut reply,"Resource %s was refused",[.Text("report")],.Some(request))?
let lines = logger.output()
```

A successful call marks the wrapper as logged, even when a filter drops its record. Reusing the wrapper suppresses duplicates. Creating a second wrapper creates new logging state. A missing response fails with `LoggingError.MissingResponse` in place of Python's attribute-access error.

Response arguments support `%s`, integer `%d` and literal `%%` with typed `DataValue` arguments. String arguments use Unicode escape formatting. Invalid patterns with arguments fail before marking the response. `Logger.log()` is the ordinary message interface. `Logger.django(debug)` applies the base logger's INFO threshold and DEBUG-only console capture. `CallbackFilter` gives a custom predicate its own state. The callback owns any additional retention limits.

## Routing and disclosure

`Logger.dispatch()` resolves a `WebRequest` through the application's `LoggingViews` service. `dispatch_task()` runs resolution and the view in a scoped child task. The caller collects the result and performs logging. `LogDispatch` accepts an optional host allowlist and language negotiation for GET and HEAD redirects to resolvable language-prefixed routes. Use these adapters after normal request parsing, host validation and CSRF enforcement. They are optional and do not install middleware on the demo.

The default request snapshot includes the method and redacts the path. Set `include_path` only for paths known to contain no private information. Keep redaction enabled for reset links and invitation tokens. Query strings, cookies, headers, POST bodies and uploaded files are excluded. Explicit snapshots can include a server-supplied request ID and trusted peer address. Do not copy untrusted forwarding headers into the peer field.

Supply safe application messages and optional `LogException` frame labels. No automatic traceback or local variables are collected. Control characters are escaped on output. Escaping does not remove secrets. Explicit messages and exception summaries still require review. Use `ServerFormatter` to apply the selected HTTP status palette and `server_log_line()` for bracketed UTC timestamps.

## Delivering alerts

Attach an `AdminEmailHandler` to `Logger.email` with `MailSettings.admins`. With debug disabled, ERROR records go to the mail handler after the logger's threshold and filter. The standard connection prepares a MIME message into `logger.outbox`. A full outbox or a delivery failure returns false from the handler. No recipient means no report rendering. A custom `LogMailBackend` accepts a validated delivery, and `AdminLogSender` with `emit_using()` can override recipient selection and delivery. Optional HTML is escaped and excludes forms. See `framework/logging_email_tests.blood` for both extension points.

Drain records and mail through the application's sinks. Check `logger.dropped` when the record buffer fills. `logger.clear()` resets the records and drop count. Clear `logger.outbox` separately after processing the deliveries.
