# Loading templates across backends

`TemplateBackends` searches installed template sources by candidate name, then by backend order. A project can keep a Django template tree and a separate tree of escaped dollar templates. A request never opens a file. Build the registry at startup with the filesystem capability.

```blood
let backends = TemplateBackends.configure([
    TemplateBackendConfig { kind: .Strings,app_dirs: true },
    TemplateBackendConfig { app_dirs: true,directories: ["/srv/site/shared"],
        processors: [ContextProcessor.request()] }
],["/srv/site/news","/srv/site/blog"])?

let ctx = Context.new()
ctx.set("name","Alice & Bob")
let html = backends.render_to_string(.List(["news/detail.html","fallback.html"]),ctx)?
```

The strings backend searches `template_strings/` in each application. The Django backend searches explicit directories first, then each application's `templates/`. Both read trusted UTF-8 files into snapshots. Use absolute POSIX paths and exact relative template names such as `news/detail.html`. The loader treats directory names and filenames as separate path components. A lookup never reads a path outside the snapshot.

The default aliases are `dummy` and `django`. Set `alias` for repeated backend types. Use `loaders: .Some([.Filesystem,.AppDirectories])` to choose loader order explicitly and disable the default Django compilation cache. Explicit loaders and `app_dirs: true` conflict.

```blood
let page = backends.get_template("news/detail.html","django")?
let body = page.render(ctx,.Some(request.clone()))?
let choice = backends.select_template(.List(["news/special.html","news/detail.html"]))?
let alternate = choice.render(ctx)?
```

The first match wins. Syntax errors in a match stop selection. A `TemplateLoadError` with `failure == .Missing` carries a `chain` of attempts, each containing the backend alias, candidate name, tried origins and reasons. A missing alias reports a configuration error. A loaded template keeps its own snapshot, including the registered tag libraries. Reuse it for repeated renders where appropriate.

## In-memory sources and escaping

```blood
let sources = Templates.new()
sources.load_memory([("welcome","Hello $$name!")])
let strings = TemplateBackend.new(.Strings,move sources)
let welcome = strings.get_template("welcome")?
let ctx = Context.new()
ctx.set("name","Alice & Bob")
assert welcome.render(ctx)? == "Hello Alice &amp; Bob!"
```

Blood uses `$$` for a literal dollar sign in source strings. In a template file, write `$name` or `${name}`. A doubled dollar sign in a template file produces one literal dollar sign. Unknown or invalid placeholders stay intact. Substitution uses ASCII identifier names and never expands replacement text a second time. Plain values are escaped. Use `Context.set_safe()` only for trusted HTML. The strings backend does not evaluate dotted lookups, tags, filters or application callbacks.

Use `TemplateBackends.from_engines(existing)` to adapt a registry of existing Django engines. Use `TemplateBackend.new(.Django,move engine)` to adapt one engine and preserve its libraries. The Django backend supports processors that receive the current request. Explicit context values take precedence. With a request, the strings backend reserves `$csrf_input` for the hidden field and `$csrf_token` for the masked token.

## CSRF-aware rendering

When using a live `CsrfGuard`, call `page.render_with_csrf(request,mut guard,ctx)?`. Call the guard's normal verification and cookie or session completion methods around rendering. Rendering runs processors once, requests a masked token only when a placeholder or tag is used, and publishes changed guard state only after success. An application supplying a masked token directly on `request.csrf_token` can use `render()`. A strings template requesting CSRF without an available request token raises a render error. The loader does not perform request verification.

## Development reloads

```blood
let state = TemplateReloader.new(TemplateReloadConfig {
    working_directory: "/srv/site",
    applications: ["news","blog"],
    backends: [TemplateBackendConfig { app_dirs: true,directories: ["shared"] }]
})?
let subscriptions = state.watch_for_template_changes()
```

Pass each directory and recursive glob from `subscriptions` to your file watcher. Forward each changed path to `state.template_changed(path)?`. A matching event reloads the configured Django directory snapshots and the default form engine together. The returned `TemplateReset` describes loader counts. A successful reset increments `state.generation` once. The result is `.None` for changes outside watched directory boundaries and source files ending in `.py` or `.blood`. Set `forms: .None` when forms share the project engines. Provide `framework_directory` to exclude bundled app templates from discovery.

A failed directory read or invalid UTF-8 leaves the previous snapshots available. Syntax checking remains lazy. Explicitly acquired templates keep the old snapshot until reacquired. The strings backend is excluded from Django's reload hook. Rebuild that registry explicitly after editing dollar templates. This API supplies subscription data and a reset hook. It does not start a watcher, import Python modules, or run Jinja2.

## Compatibility tests

The native tests use the Django 5.2.20 fixtures in a memory filesystem, including separate template directories, malformed input, request processors and masked tokens. Two shared methods for syntax errors and form HTML are skipped by the upstream dummy backend. Their native assertions exercise only the Django backend and carry `related` labels. Directory paths use Blood's POSIX string paths. Backend identity is the configured unique alias.

Run `blood test --frozen --engine native template_backend_loader_tests.blood template_backends_tests.blood template_reload_tests.blood` from the framework directory. The corresponding upstream suites are `template_loader`, `template_backends` and `template_tests.test_autoreloader`.
