# Scoped settings

`LazySettings` holds a configuration local to an application or test. Pass it by mutable reference to code that reads settings. Each instance has its own override stack, script prefix and change receivers.

~~~blood
provide { std.sys.Host } {
    let settings = LazySettings.new()
    settings.configure([
        ("DEBUG",.Bool(false)),
        ("ALLOWED_HOSTS",.List([.Text("example.org")])),
    ])?
    let patch = SettingsOverride {
        values: [("DEBUG",.Bool(true))],
        edits: [SettingEdit {
            name: "ALLOWED_HOSTS", action: .Append, items: .Text("localhost"),
        }],
    }
    patch.run(mut settings, |mut scoped: LazySettings| {
        assert scoped.get("DEBUG")? == .Bool(true)
        assert scoped.get("ALLOWED_HOSTS")? == .List([.Text("example.org"),.Text("localhost")])
    })?
    assert settings.get("DEBUG")? == .Bool(false)
}
~~~

## Loading and reading

- `configure(options)` accepts uppercase keys. A second call raises `SettingsError.Runtime`. Supply `.Some(custom_defaults)` as the second argument to replace the built-in defaults. Lowercase default keys are ignored.
- For lazy loading, construct `LazySettings.from_module(SettingsSource { name: "project.settings", values: module.values.clone(), dynamic: module.dynamic.clone() })` from a `SettingsModule`. For example, `SettingsModule.from_http(config)` supplies the HTTP config's hosts, trusted origins and slash policy. Give the source a nonempty name. Static entries precede dynamic ones. An explicit `setup()` or the first lookup evaluates the source. If validation fails, setup can be retried.
- Module setup validates list and tuple settings and checks a nonempty time zone against the configured zoneinfo directory when present. It leaves the host's environment unchanged. Reading an empty `SECRET_KEY` raises `SettingsError.ImproperlyConfigured`.
- `get(name)` returns a `DataValue`. Use `names()`, `is_overridden(name)`, `set(name,value)` and `delete(name)` for introspection and changes. Explicit values count even when equal to a default. A deleted key becomes inaccessible inside the override.
- `set_script_prefix(path)` controls relative media and static URLs. Omit the argument to restore the root prefix. Prefix changes are independent of value overrides.
- `is_secure(metadata, underlying)` evaluates the configured proxy header from request metadata, using the leftmost comma-separated value. If the header is absent, it falls back to the underlying scheme. Only accept forwarded headers from a trusted proxy that strips incoming client-supplied copies.

## Nested overrides

Prefer `patch.run(mut settings, body)` for automatic restoration, including after a failing callback. Manual scopes use `let token = settings.enable(patch)?` followed by `settings.disable(token)?` in reverse order. A token belongs to the instance that returned it. Create a patch at any time. It snapshots the active parent values on entry.

A fixture can use `patch.begin(mut settings, setup)?` to obtain a token and setup result. It restores immediately on setup failure. Otherwise call `disable(token)` at teardown. Use `parent.inherit(child)` to combine fixture declarations without changing either original. Child assignments win, then inherited list operations precede child operations. A separate method override can run inside that fixture.

List operations accept a string as one item or a list or tuple of items. Append and prepend leave existing items in place. Remove drops all matching items. Edits are staged before callbacks run.

Use `connect(SettingReceiver { id, handle, state })` to observe entry and exit. The handler takes its previous `DataValue` and a `SettingChange` and returns a result containing the next state or a `SettingsError`. Read it via `receiver_state(id)` and unregister with `disconnect(id)`. A failed entry triggers restoration. Every receiver gets an exit notification for every affected key even when an earlier receiver fails. The original entry or body error takes precedence over cleanup errors.

## Boundaries

Built-in values cover common settings used by this API. Supply other project settings explicitly. The source name identifies data supplied by the embedding program. It does not import Python modules, read an ambient settings environment variable or reconfigure the running web server. Overrides do not reload the app registry or reset caches. Receivers are scoped synchronous callbacks. Fixture wrappers model setup, inheritance and method overrides in Blood. Python class reflection, unittest subclass checks, super-method recursion and warning source filenames remain outside this API.
