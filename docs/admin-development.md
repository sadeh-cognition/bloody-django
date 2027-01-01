# Admin documentation metadata and development server

## Describing a model

`get_readable_field_data_type(field)?` returns the plain text description for a
Briar `Field`. Text fields include their maximum length when specified. A custom
type can implement `AdminFieldData` or provide its metadata directly.

```blood
let info = AdminFieldInfo {
    class_name: "Amount",
    description: .Some("%(unit)s (%(size)d%%)"),
    attributes: QueryDict.from_pairs([("unit","Grams"),("size","15")]),
}
assert get_readable_field_data_type(info)? == "Grams (15%)"
```

Descriptions support named string and decimal substitutions and literal
percent signs. Missing keys, invalid substitutions, and passing a name in
place of a field return typed errors. An absent description falls back to the
class name. Escape the result before including it in HTML.

## Looking up the current view

Use an explicit route-name table to describe functions, class-based views or
callable objects. Inside the handler, after resolving the route and obtaining
the authenticated or anonymous `RequestIdentity`, invoke the middleware.

```blood
let docs = XViewMiddleware { views: [
    ("polls-detail",.Class("polls.views","DetailView")),
    ("polls-vote",.Function("polls.views","vote")),
] }
if docs.process_view(req,.Some(identity))? is .Some(response) {
    return response.clone()
}
```

A HEAD request by active staff for a registered route receives a 200 response
with the qualified name in `X-View`. Ordinary requests continue to the view.
An absent identity signals that authentication middleware was omitted.
Pass `.Some(identity)` even for anonymous users. Optional `internal_ips`
can also permit a trusted peer. Supply the actual peer address as the third
argument from the transport only. Forwarded headers are untrusted here.
This API covers field descriptions and request middleware. It does not expose
a browsable documentation site or import Python objects.

## Starting a development server

`RunserverCommand` is an application-runner API. A project can dispatch the
`runserver` subcommand with `cmd.run_from_argv(argv)`. Its result contains a
`CommandResult` for help or errors, or a `DevelopmentServer` launch plan.
A project can also create the plan directly.

```blood
let cmd = RunserverCommand {}
let server = cmd.prepare(["--noreload","127.0.0.1:8000"],[],true)?
let checks = RunserverChecks { registry }
server.serve(mut checks,.Some(loaded))?
```

Here `registry` holds the project's system checks and `loaded` is a
`LoadedMigrations` from its migration loader. Omit the second argument to
`serve` when the application has no migration graph. Provide your `Site`,
`PasswordEngine` and host effects around the call. The boolean in
`prepare` selects CLI behavior, including default checks. Programmatic
invocations default to skipping system checks and accept typed keywords.
Use `RunserverCommand { check_tags: ["security"] }` to narrow the selection.
`RunserverCommand.check_database(mut db,loader)?` compares the graph to
the migration ledger without creating that table.

The built-in server runs a single event loop until SIGINT or SIGTERM. A
project implementing its own reload or worker strategy can inspect
`use_reloader` and `use_threading`, call `preflight`, then `bind` and
`on_bind`. Those parsed preferences do not automatically create processes
or threads. The caller owns a descriptor returned by `bind`. Port 0 lets the
operating system choose an available port. Use the actual port from
`std.sys.Net.local_port` in the banner. `--settings` records a profile name
for the caller. Supply the resolved `Settings` on the command. Addresses
default to loopback. Custom DNS names require an explicit resolver and
`debug: false` requires a nonempty host allowlist. Use this server only for
local development.
