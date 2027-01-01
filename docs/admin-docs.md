# Admin documentation

Mount `doc_routes()` behind the normal gateway and dispatch those requests to `docs.serve(request,mut db)?`. Mount `AdminPortal.account` at the default admin login and logout URLs. Use the same session database, host validation and CSRF middleware as the rest of the admin.

~~~blood
let docs = AdminDocs { models: doc_auth_models() }
docs.pages.engines.register("default",Templates.new())
let pattern = route("polls:index","/polls/",[.Get])
docs.pages.register_view(move pattern,AdminView.Function("polls.views","index"),
    "Browse the latest questions.\n\nSee :model:`polls.Question`.")
let patterns = doc_routes(docs.base)
~~~

`AdminDocs.serve` loads the current user from the session. Inactive, anonymous and non-staff users go to login with a local return URL. Models require a staff superuser or the app's view or change grant. Model documentation uses `DocModel` entries supplied by the app. A schema describes real database columns. `DocColumn`, `DocCollection` and `DocMember` describe labels, relationships, methods, arguments, properties and docstrings. The application must keep these definitions aligned with its public model API.

`DocPages.register_view` associates routes with their public names and documentation. Dynamic URL configurations can provide `urlconf`. `DocPages.load_templates` loads snapshots of templates. The first configured engine supplies the tag, filter and template indexes. With no engines those indexes are empty. `use_sites` resolves optional site metadata. Only expose templates and documentation intended for all staff with access. The lower-level `page` function accepts an already trusted identity and grants. Never populate those from client headers or form data.

The [markup renderer](../framework/admin_rst.blood) supports the tested paragraphs, headings, lists, emphasis, literal text and documentation links. It escapes raw HTML and never reads files, makes network requests or executes directives. `RstSource` supplies a name for diagnostics and an optional mount path. The default role is local to a publisher. Warnings are available as data. This subset does not support every Docutils directive or import Python objects. `available = false` selects the Django-compatible diagnostic page. Python and Docutils are used only for reference tests.

## Reproduce the comparison

From `framework` run `blood test --frozen --engine native admin_doc*tests.blood admin_rst*tests.blood`. From `compatibility` replay the Django tests separately.

~~~sh
uv run --locked --with docutils==0.23.2 python doc_ports.py --results /tmp/admindocs.csv
~~~

The [replay](../compatibility/doc_ports.py) accepts `--archive` for a local copy of the locked source. It checks all 64 executions including inherited cases. The original inventories skipped those 49 definitions. The core suite therefore keeps their `related` labels. The combined report requires matching reference results, verified native results in both modes and source locations in the reviewed suites. Only the combined report counts these as named adaptations.
