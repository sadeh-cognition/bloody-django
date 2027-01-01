# Error pages and private diagnostics

`DebugView` connects [route resolution](../framework/urls.blood), technical error pages, public [error templates](../framework/view_errors.blood) and the request logger. The default `debug: false` keeps exception details out of the public error response. Enable detailed pages only for trusted local development.

## Handle a failure

Call `handle` from an existing view that already passed host, method, request size, CSRF and application authorization checks. It returns a buffered `HttpResponse`. Convert it with `to_http()` if the surrounding handler returns `http.Response`.

```blood
priv fn unavailable(req: WebRequest,mut log: Logger) -> HttpResponse
    needs { std.sys.Random,std.sys.Clock } fails { ResponseError,TemplateError,LoggingError } {
    let boundary = DebugView {}
    let failure = DebugFailure.new("LookupError","Missing inventory entry")
    boundary.handle(req,failure,mut log,DiagnosticOptions { view: "inventory.detail" })?
}
```

For a group of fallible handlers, set `DebugView.routes` and call `dispatch(req,mut logger,handler)`. The callback receives the resolved request and returns `Result<HttpResponse,DebugFailure>`. The optional `views` mapping associates route names with function or class names for the report. An unmatched URL produces a resolver 404. A 404 raised by an identified view shows the matched route and public view label in debug mode.

Technical 400 and 500 pages negotiate HTML or plain text using the request's Accept header. A 403 always uses the public error handler. **Pass only a public explanation for 403.** A custom 403 template receives it as `exception`. The built-in response uses the standard forbidden heading. Provide trusted templates in `errors.templates` or select a `TemplateBackend`. The `Logger` records warnings and errors, with paths omitted by default. Keep bad-request messages suitable for logs.

## Inspect a report locally

```blood
priv fn private_report(req: WebRequest) -> str {
    let failure = DebugFailure.new("ValidationError","Unable to process payment")
    failure.sensitive_post = .Names(["card_number","verification_code"])
    failure.frames.push(DiagnosticFrame {
        filename: "checkout.blood",function: "charge",lineno: 1,
        locals: [("attempt",.Value(.Integer(2))),("input",.Post(req.post.clone()))],
    })
    let report = ExceptionReporter.for_request(req,.Some(failure))
    report.get_traceback_text()
}
```

Use `ExceptionReporter.new()` to report without a request. Supply an optional error or a standalone message. Application code supplies explicit frame data, source lines, optional notes, and exception links. `failure.chain(previous,.Cause)` adds a direct cause. `.Context` records an earlier error and `.Suppressed` hides its traceback. Sensitive POST markings carry over across the chain. `DebugFailure.from_template` accepts a real `TemplateDiagnostic` from `Templates.check_template`, including attempted loader paths. `from_database` maps SQLite constraint failures to integrity errors and other database failures to operational errors, without exporting SQL or parameters.

- `get_traceback_html()` escapes text, displays selected frame locals and includes a plain-text copy. `get_traceback_text()` excludes frame locals. Uploaded file metadata is retained without body bytes. Individual formatted local values over 4096 bytes are abbreviated.
- `report.mail_admins(settings,mut outbox)` prepares plain and HTML alternatives using the local `MailOutbox`. Reports contain private information. Restrict access to the recipient list and outbox.
- `DebugView.reporter` applies configured filters and settings. A `DiagnosticOptions` argument can override the policy for one request. `technical_response` explicitly requests a detailed report irrespective of the debug flag. Use the normal `handle` or `dispatch` boundary for production traffic.
- `DiagnosticLayout.Templates` takes trusted HTML and text templates with `title`, `view` and `exception`. A `.Render` callback receives the full report and a boolean selecting HTML. Custom renderers are responsible for escaping their output.

## Redaction limits

Settings and header keys are matched case-insensitively against the configured hidden substrings. Session cookies and raw Cookie headers are masked. Nested dictionary, tuple and list values retain their structure. Callable settings are displayed without evaluation. Configure `filter.session_cookie_name` when using a nondefault session cookie name.

Mark sensitive POST fields and frame locals with `.All` or `.Names([...])`. By default these marks apply when debug is off. Choose `filter.activation = .Always` to enforce them in both modes. Keep credentials and personal information out of source, filenames, exception messages, notes and unmarked values. These reports cannot infer secrets from arbitrary text. A diagnostic URI may contain an untrusted host. Never use `get_raw_insecure_uri()` to build outbound URLs.

The adapter captures synchronous, explicitly provided metadata. It does not introspect Python frames, async coroutine registries or traceback cycles. It provides no external paste service. A custom reporter or filter is supplied per boundary or request, without a process-wide subclass registry.

## Verification

The native tests correspond to 74 passing methods from Django 5.2.20's `view_tests.tests.test_debug`. They exercise HTTP routing, SQLite errors, negotiated responses, request metadata, multipart forms, template diagnostics, sensitive function arguments, and plain and HTML mail. Two additional regressions cover production redaction and nested repeated POST data. From `framework` run `blood test --frozen --engine native debug_*tests.blood`.
