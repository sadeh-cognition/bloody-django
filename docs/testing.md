# Testing through the application

[Briar's in-process client](../framework/client.blood) sends requests to a `briar.Site` through the same `briar.Gateway` used by the server. It uses Blood's `http.call_req` to exercise HTTP/1.1 framing, middleware, routing and response headers without listening on a port. Each client owns a cookie jar. A separate client represents a different visitor.

## Save a note in a generated project

The following example works in the Notebook workspace generated with `polls startproject`. Find it in `app/main_tests.blood` and run `blood test --frozen app/main_tests.blood` in that workspace. A temporary database lets the test exercise the real migrations, view and form without touching development data. The helper closes its connection before the first request opens another one.

```blood
namespace site

priv fn prepare_notes(path: str)
    needs { std.sys.Fs, std.sys.Random, std.sys.Clock } fails { bsqlite.Error } {
    let db = briar.open_database(path)?
    defer bsqlite.Database.close(move db)
    briar.db_migrate(mut db, history(), 2)?
}

test "saving a note requires the form token and follows the redirect" {
    provide { std.sys.Host, briar.PasswordEngine } {
        let dir = std.r#test.TempDir.with_prefix("notebook")?
        defer std.r#test.TempDir.close_quiet(move dir)
        let path = dir.join("notes.db")?
        prepare_notes(path)?

        provide { Notebook(move path) } {
            let client = briar.TestClient.new()?
            let form = client.get("/")?
            assert form.status == 200
            assert client.cookie("csrftoken").is_some()
            let fields = [("text", "Tea & coffee")]
            assert client.post("/", fields)?.status == 403
            let saved = client.submit("/", form, fields, true)?
            assert saved.status == 200
            assert client.redirects.len() == 1
            assert client.redirects[0] == ("/", 302)
            assert saved.body_text()?.contains("Tea &amp; coffee")
        }
    }
}
```

The first POST intentionally leaves out the CSRF field. `submit` then extracts the hidden value rendered by `{% csrf_token %}` in the GET response, encodes the supplied fields and appends the token. The matching cookie is sent automatically. This exercises the CSRF check on both requests.

## Client API

Bind the site in a `provide` block, then call `briar.TestClient.new()?`. The defaults use HTTP and `localhost`. For a secure request on a custom host, pass `briar.TestClient.new(briar.Settings { scheme: "https", allowed_hosts: ["app.test"] }, "app.test")?`. This simulates the origin and Secure cookie rules inside the application. It does not negotiate TLS.

| Operation | Usage |
| --- | --- |
| Read | `client.get(path, follow, headers)?` |
| POST form fields | `client.post(path, fields, follow, headers)?` |
| Submit a form with a CSRF token | `client.submit(path, form_response, fields, follow, headers)?` |
| Send any method with raw bytes | `client.request(method, path, body, headers, follow)?` |
| Extract a template token | `briar.TestClient.csrf(form_response)` returns an optional string. |
| Look up a stored cookie | `client.cookie(name, path)` defaults to the root path. |
| Reset the cookie jar | `client.clear_cookies()` |

Pass fields and headers as sequences of string pairs. This preserves duplicate form keys. All headers default to empty. The client owns the `Host` and `Cookie` headers and supplies a same-origin `Origin` for unsafe methods unless explicitly overridden. Form methods set `Content-Type` themselves. For JSON or multipart bodies use `request` with the appropriate content type and an `X-CSRFToken` header.

Responses use `http.TestRes`. Check `reply.status`, `reply.header("Location")`, `reply.headers_all("Set-Cookie")`, `reply.body`, `reply.body_text()?` or `reply.json<MyType>()?`. The `error` field records transport or parser failures. HTTP errors such as 403 and 404 are normal responses.

## Library boundary

The [application checks](../scripts/check_apps.py) generate a fresh Notebook workspace and add [three consumer tests](../scripts/consumer_tests.blood) only in that disposable copy. The tests import Briar like an application would. They exercise session-backed notifications across database reads, cached counts, humanize templates, page links, conditional responses and query dictionaries. The normal generator includes the two Notebook-specific tests.

## Redirects and limitations

Redirect following defaults to false. With `true`, the client resolves same-origin relative or absolute locations, strips fragments, sends cookies for the new path and records `(target, status)` entries in `client.redirects`. The final request target is `client.path`. A 301 or 302 after a POST becomes a GET. A 303 becomes a GET except for HEAD. A 307 or 308 preserves the method and body. Set `client.max_redirects` to override the default limit of ten.

`briar.TestClientError` distinguishes malformed targets, reserved headers, missing CSRF inputs, cross-origin redirects and redirect-limit failures. The token reader expects Briar's generated hidden input syntax. For custom markup, supply the token directly through `post`. Cookie expiration follows the supplied clock. Use `std.sys.Clock.Test` and `std.sys.Clock.TestControl.advance` for deterministic expiry tests.

See the [native client tests](../framework/client_tests.blood) for additional examples. Use the [real HTTP and browser checks](../compatibility/README.md) to cover network behavior, form interactions and rendering.
