# Testing views, sessions and uploads

These helpers extend [the in-process test client](testing.md). They use the actual gateway, cookie jar and request parser. Use a disposable test database and a dedicated recorder per test. Do not mount the recorder or expose client authentication helpers in a production handler.

## Observe responses

An instrumented test site explicitly calls `templates.observe(name, context)?` wherever a render should be visible to the test. This renders once and records the engine's template trace. Declare `ClientProbe` in the site's needs and provide `ClientRecorder` for the test. The returned `ObservedResponse` contains the ordinary `ClientResponse` in `response` and the test data in `events`.

```
provide { std.sys.Host, briar.PasswordEngine, briar.ClientRecorder, LibraryTestSite } {
    let client = briar.TestClient.new()?
    let result = client.observe(.Get, "/books/")?
    result.response.assert_contains("Books")?
    result.events.assert_used("library/book_list.html", .Some(1))?
    result.events.assert_not_used("library/error.html")?
    assert result.events.context.require("title")? == "Books"
}
```

`LibraryTestSite` above is an application-provided site. In an instrumented endpoint, call `form.observe()` on a `PresentedForm` to expose a snapshot of field and non-field errors. Assert a field error with `result.events.form()?.assert_error("email", "Enter a valid email address.")?`. This snapshot omits the submitted values, validators and file contents.

For a mail-sending view, scope `provide { briar.CaptureMail } { ... }` around the call to `EmailMessage.send()`. The envelope service prepares the message normally and captures the subject, plain body, sender and visible To addresses in `result.events.outbox`. It does not open a transport connection. A recorder may contain personal data, so use synthetic fixtures and avoid logging the snapshots.

The observer stores one snapshot of explicit text values per rendered template, including inherited templates. Parent and include frames receive the supplied render context. Renderer-internal local variables, arbitrary objects and template-local assignments are outside this API. `ContextList.get` searches from the first render, `keys()` returns the union and `require` fails on missing keys. `observe` groups all instrumented renders from one send, including followed redirects. Nested observations use separate frames. Use one sequential observation stream per recorder, even when dispatching from multiple workers. The mutex protects storage and does not assign concurrent requests distinct stacks.

## Authenticate test clients

Install `auth_models()` and `backend_session_model()` in the test database. Mount a site reading that same database and backend chain.

```
let chain = briar.AuthBackends.new([briar.AuthBackend.database()])?
assert client.login(mut db, chain, "reader", "fixture-password")?
let identity = client.identity(mut db, chain)?
assert identity.is_some()
let previous = client.logout(mut db, chain)?
assert previous.is_some()
```

`force_login(mut db, chain, fixture_user)?` seeds a real session without password verification. Use it only with trusted fixtures. A stale primary key, missing record or inactive user is rejected. Supply an explicit backend as the fourth argument, or the client chooses the first configured model or verification backend. Session rotation and permission checks still run. `login_with_signal` and `logout_with_signal` take an explicit `Signal<Option<User>, State>` and mutable listener state. Successful logins emit the user, and logging out an anonymous client emits `.None`.

The anonymous session table `session_model()` is optional. Read it with `let state = client.session(mut db)?`, modify it with `state.set("theme", .Text("dark"))` and persist the cookie with `client.save_session(mut db, mut state)?`. Anonymous sessions use a different cookie from the authenticated `sessionid`. Signing in preserves the anonymous cookie. Signing out clears the client's cookies and revokes its active authenticated session. It does not delete the anonymous row from storage.

## Multipart fixtures

```
let file = briar.UploadedFile {
    field: "document", name: "notes.txt", content_type: "",
    data: std.bytes.of_str("Test document"),
}
let data = briar.Multipart { pairs: [("tag","one"),("tag","two")], files: [move file] }
let options = briar.ClientOptions.multipart(data)?
options.auto_csrf = true
let reply = client.send(.Post, "/upload/", options)?
```

An empty content type enables extension-based guessing, falling back to `application/octet-stream`. `UploadedFile.fixture(field, fd, name)?` reads a bounded regular file from an open descriptor. The caller retains the descriptor and closes it. Omit the name to use the field name. Supplied paths are reduced to a basename before serialization.

The default request budget is 1 MiB and 1,000 parts. Choose a different boundary if file data contains a matching delimiter. Invalid header values, invalid names and payload collisions fail before dispatch. The ordinary gateway limits remain in force. `auto_csrf` supplies valid test credentials for unsafe methods. Omit it when testing rejection of missing tokens.

## Task and request testing

Use `client.asend(method,path,options)?` inside a task provider such as `std.tasks.Tasks = std.tasks.PoolTasks`. The client builds the request, runs each gateway visit in a worker, joins it, then applies response cookies and follows redirects. The caller retains the cookie jar, redirect list and form callbacks. One client represents one sequential browser session. For isolated tests, `RequestFactory.asgi` constructs an ASGI scope, normalized metadata, query parameters and a bounded body reader.

`client.auto_csrf = true` supplies valid tokens for all unsafe requests through `send` and `asend`. The default is false. Explicit token headers take precedence. Configure `ClientSetup` and call `TestClient.configured()?` to customize client creation per test.

A response carries both a snapshot of the submitted environment in `request.meta` and a typed request in `request.web`. Call `request.web.test_environ()?` to reconstruct the environment. The router propagates a route's optional `view_class` name to its resolution. Store application-specific request metadata in `WebRequest.attributes`. Context processors receive this metadata when the request context is copied.

## Handled view failures

Implement `FallibleClientViews` and provide `CaptureClientFailures` with `ClientRecorder`. A view returns a typed error or an HTTP response. Calling `client.checked` propagates the error after restoring the enclosing request's recorder frame. With `raise_exception: false`, examine `events.exception` alongside the 500 response. Errors include the kind, message, arguments and request frames. Frames identify the path and handler, without a Python interpreter traceback. The response body contains no captured error details. Use a separate recorder per concurrent client.

## Fixture identity and storage

`client.stored_session(engine,options)?` reads from the active `SessionStorage` layer. An unrecognized engine fails before the session is read. `FixtureLogins.new` creates a short-lived, per-test signing key for a separate cookie. The fixture projects the login, password hash and roles from a trusted SQL query with one bound login parameter. `fixture_login` verifies the password. `fixture_force_login` rechecks the supplied identity against the database. Only explicitly named fixture users can be inactive. Neither operation creates a normal authenticated browser session. Keep these APIs and the fixture-specific view outside the production server. Clearing the cookie on fixture logout cannot revoke a previously copied cookie.

## Response snapshots

Call `client.snapshot(response)` immediately after a visit. `snapshot.duplicate()` copies the response while sharing an immutable handle to the browser snapshot, request and resolver match. Close each handle once using `defer ClientSnapshot.close(move snapshot)`. To read parsed JSON repeatedly, use `response.document()?` and borrow its single decoded value with `document.json()`. `ClientOptions.encode_json` accepts a typed encoder for JSON and vendor JSON requests.

The redirect tests exercise HTTP 307 and 308 for all eight methods. Blood's HTTP transport disallows TRACE bodies. The TRACE cases check form data in request preparation and redirect handling, then use a bodyless request on the transport. This is a known difference from Django's test transport.

## Gateway input and stream adapters

`WsgiRequest.new` accepts WSGI metadata including the Latin-1 representation of PATH_INFO and an optional forced script prefix. Copies share the original environment. Close each copy. Use `GatewayInput` to read a declared number of bytes via a bounded reader. Transport failures surface as `InputReadError.UnreadablePost`. Invalid lengths and malformed form content are separate errors.

Provide `ResponseChunks` and a task pool for `TaskStream.anext`. When a synchronous consumer needs a task stream, `as_sync` collects it first. In the opposite direction `StreamingHttpResponse.as_task_stream` buffers synchronous input. Both adapters enforce byte and chunk limits and expose the conversion warning in the stream's `warning` field. The caller retains responsibility for closing the original source. Prefer matching the consumer to the producer to avoid buffering.
