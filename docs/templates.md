# Templates, forms, uploads and static files

These APIs live in the `briar` namespace. The [Polls views](../framework/polls.blood) and [admin](../framework/admin.blood) use them. The examples below assume the same namespace. The test files show complete calls with assertions.

## Render a list of links

```blood
priv fn recent_polls() -> str fails { TemplateError } {
    let ctx = Context.new()
    ctx.set_routes([route("polls:detail", "/polls/<int:id>/", [.Get])])
    let row = Record.new()
    row.set("id", "7")
    row.set("title", "Coffee & <Tea>?")
    ctx.append("polls", move row)

    let engine = Templates.new()
    engine.add("base", "<main>{% block body %}{% endblock %}</main>")
    engine.add("item", r#"<a href="{% url 'polls:detail' item_id %}">{{ item_title }}</a>"#)
    engine.add("index", "{% extends 'base' %}{% block body %}{% for p in polls %}{% include 'item' with item_id=p.id item_title=p.title %}{% empty %}No polls{% endfor %}{% endblock %}")
    engine.render("index", ctx)?
}
```

The renderer resolves named templates from the in-memory registry. Call `engine.prepare()?` after registration to compile the sources once. Replacing a source with `engine.add` invalidates its cached copy. To inspect the template names visited, set `engine.debug = true` and use `let (html, names) = engine.render_trace("index", ctx)?`. For a single template use `render_template(source, ctx)?`. A view can load trusted files with `std.sys.Fs.read_text` and add them to the registry before rendering.

**Keep template source under application control.** Insert user data with `ctx.set` or `Record.set`. Variables default to escaped HTML text, including both quotes. The renderer does not verify link schemes, sanitize user HTML or escape JavaScript and CSS. Restrict `safe`, `safeseq`, `ctx.set_safe` and `autoescape off` to reviewed markup. The `escapejs` filter only escapes data for a quoted JavaScript string. It cannot validate arbitrary script content.

| Feature | Syntax or behavior |
| --- | --- |
| Variables | `{{ title }}`, `{{ p.id }}`. Missing values render as empty strings by default. Change `ctx.invalid` to show a diagnostic string. Rows expose explicitly added fields. |
| Branches | `if`, `elif`, `else`, `endif`. Conditions accept `and`, `or`, `not`, equality, `is`, `is not`, `in`, `not in` and integer comparisons. |
| Lists | `for p in polls`, optional `reversed`, `empty`, `endfor`. Unpack tuples with `for key, value in rows`. Loop metadata includes counters, reverse counters, first and last. `regroup rows by category as groups` groups consecutive records, including by a filtered key such as `created|date:'m'`. Access `group.grouper` and iterate `group.list` inside the outer loop. |
| Composition | `extends`, `block`, `block.super`, `include` with optional `with` assignments and `only`, `with`, `comment`, `{# ... #}` and `verbatim`. |
| Links | Set routes on the context. `{% url 'polls:detail' id=p.id %}` uses the request router's reverse lookup. `as target` permits an absent URL. `{% static 'site.css' %}` uses `ctx.static_url` (default `/static/`) and URL-escapes the path. `get_static_prefix` and `get_media_prefix` expose the active prefixes, with optional `as name` assignment. |
| Other tags | `csrf_token`, `cycle` with optional name and `silent`, `resetcycle` with optional name, `ifchanged`, `firstof` with optional `as name`, `querystring`, `now`, `spaceless`, `templatetag`, `widthratio`, `filter`, `autoescape`, `load static i18n cache`, `trans`, `translate`, `blocktrans` and `blocktranslate`. |
| Filters | `escape`, `force_escape`, `safe`, `default`, `default_if_none`, `upper`, `lower`, `length`, `pluralize`, `add`, `cut`, `wordcount`, `linebreaksbr`, `urlencode`. |

Additional filters support the following operations.

- Use `first`, `last`, `make_list`, `slice` on text, `join`, `safeseq` and `escapeseq` to process sequences.
- Use `center`, `ljust`, `rjust`, `capfirst`, `title`, `linebreaks`, `linenumbers`, `wordwrap`, `truncatechars`, `truncatewords` and basic string widths in `stringformat` to format text.
- Use `urlize` and `urlizetrunc` for links, `unordered_list` for nested lists and `truncatewords_html` or `truncatechars_html` for balanced markup. The latter preserve input tags and are unsuitable for sanitizing untrusted HTML.
- Format byte counts with `filesizeformat` and test divisibility with `divisibleby`. The `floatformat` filter supports a precision and the grouping and localization suffixes `g` and `u`. Use `ctx.set_number_grouping(separator, width)` to customize grouping with `gu` or `ug`. English, French and German formatting rules cover selected numeric and date values.
- Other filters include `get_digit`, `yesno`, `phone2numeric`, `addslashes`, `striptags`, `iriencode`, `escapejs` and ASCII `slugify` with common Latin accent folding. Never use `striptags` as an HTML sanitizer.

Use the typed context setters to distinguish strings from integers, booleans and null values. For example, the string `"0"` is truthy and the integer zero is false.

```blood
let ctx = Context.new()
ctx.set_int("count", 0)
ctx.set_bool("active", true)
ctx.set_null("alias")
ctx.set_sequence("names", [TemplateItem { text: "Jo" }, TemplateItem { text: "Lee & Pat" }])
let result = render_template("{{ names|join:', ' }}", ctx)?
assert result == "Jo, Lee &amp; Pat"
```

For dates and times, call `ctx.set_date(key, day)`, `ctx.set_time(key, clock)` or `ctx.set_datetime(key, day, clock)` with Blood's `std.time.Date` and `std.time.TimeOfDay`. The `date` and `time` filters support common Django markers and English month and weekday names. For `timesince` and `timeuntil`, supply an explicit comparison or call `ctx.set_reference_time(now, offset_seconds)?` before rendering. Elapsed periods use calendar years and months down to minutes. `ctx.set_instant` accepts UTC timestamps. Mixing naive and aware inputs returns an empty result. Named time zones and locale-specific date formats are outside this implementation.

### Query parameters, clocks and request namespaces

Use `ctx.set_query(query)` with the request’s `QueryDict`. The renderer copies the query before changing it. The tag accepts a named query as its first argument. Bind one with `ctx.set_query(saved, "saved")`. Each keyword replaces a key, a sequence supplies repeated values, and `None` removes the key.

```blood
let ctx = Context.new()
ctx.set_query(QueryDict.parse("page=2&tag=x&tag=y"))
let links = render_template("{% querystring page=None q='x & y' as link %}{{ link }}", ctx)?
assert links == "?tag=x&amp;tag=y&amp;q=x+%26+y"
```

`{% now "Y-m-d" as today %}` uses the reference timestamp and fixed offset supplied with `ctx.set_reference_time`. A missing reference clock produces `TemplateError.Missing`. The `url` tag accepts an application namespace and an instance selected by `ctx.set_current_app("polls", "staff")`. If a route named `staff:detail` is available, this resolves `polls:detail` in that instance. Set the instance to an empty string to resume default lookup.

### Collections and template values

Use `ctx.append_tuple("pairs", [first, second])` for rows of `TemplateItem` values. Use `Record.set_item` for typed record fields or `row.set_list("children", "thread-7")` to associate a field with rows bound under `thread-7` on the same context. List references preserve nested loops through `with` and `include`. Recursive includes count towards the render depth limit.

To include a template value, use `ctx.set_template("component", trusted_source)`. An ordinary string supplied to `{% include component %}` is looked up as a template name. A sequence of names selects the first registered source. Only pass trusted template code to `set_template`. This restriction also applies when constructing a `TemplateItem` with `kind: "template"`.

Use `engine.render_into("index", mut ctx)?` if a view needs top-level variables assigned during rendering, such as `{% firstof display_name email as label %}`. Scoped variables remain local. If rendering fails the context retains its original values.

Sort records with `{% for person in people|dictsort:'age' %}` or `dictsortreversed`. Use `row.set_item("age", TemplateItem { text: "12", kind: "integer" })` for integer ordering. Text sorts by Unicode code point. Equal values retain their original order. Integer indices select tuple cells. Missing, private and incompatible keys produce an empty result. The public `dictsort(rows, field, reverse)` helper accepts a `TemplateItem` for the key and returns an optional vector of records.

To render nested bullets, follow a parent item with a `TemplateItem` whose `kind` is `"list"` and whose `children` hold its nested items. Rendering supports 48 levels and escapes each item independently. `ctx.set_lazy(key, value)` defers an `HtmlValue` callback until access. `ctx.set_message(key, id)` resolves translated text in the active locale. `ctx.set_days(key, days)` supplies a whole-day offset for `date_value|add:offset`.

### Load templates from directories

Call `engine.load_directory(root)?` with the `std.sys.Fs` capability to snapshot a trusted template directory. Call it for each directory in priority order. Files in an earlier directory take precedence, and a template extending its own name can use the next matching source. The directory loader skips symbolic links, reads UTF-8 files eagerly and stops at 32 directory levels. Create a fresh registry to reload a snapshot. Applications should restrict the roots to reviewed template files.

```blood
let engine = Templates.new()
let _ = engine.load_directory("/srv/site/templates")?
engine.prepare_name("polls/index.html")?
let html = engine.render("polls/index.html", Context.new())?
```

A plain template name starts at the registry root. Relative names in `extends` and `include` resolve from the containing source, including paths such as `../base.html` and `./item.html`. Relative paths cannot escape the root. `engine.origin(name)` returns file metadata for directory entries. To cache just one source use `prepare_name`, which leaves unrelated sources untouched.

### Compose loaders and cache parsed templates

Use `engine.load_memory([("index.html", source)])` to append a layer of named sources and `engine.load_directories(roots, .Filesystem)?` to load a group of trusted roots. Pass `.AppDirectories` with the directories of explicitly installed apps. The first matching layer wins. A template extending its own name advances to the next matching layer. The filesystem loader accepts UTF-8 only.

`engine.get_template(key)?` returns a handle carrying origin metadata and caches the parsed template. `engine.render_loaded(key, ctx)?` keeps successfully parsed parents and includes, including the distinct layers of a self-extending chain. Use `engine.cached_template(key)`, `engine.cache_size()` and `engine.clear_cache()` to inspect and reset the cache. `engine.miss(key)` reports a cached lookup failure. When debugging is enabled the entry contains a diagnostic with the paths tried. Loading a new source clears its miss. Avoid exposing these paths in HTTP responses.

`TemplateEngines.new()` creates a registry of named snapshots. Register an engine using `registry.register("main", move engine)`. `registry.get_default()?` retrieves the first configured engine and `registry.get(alias)` selects one by name.

### Bind dictionaries and JSON

`ctx.set_mapping(key, entries)` stores a flat dictionary of `TemplateEntry` values. Each entry has a string `key`, a scalar `TemplateItem` value and an optional `integer_key` flag. Dotted lookups prefer string keys. `{{ data|json_script:"payload" }}` wraps a mapping, scalar or scalar sequence in a JSON script element. Escaping protects the HTML boundary. Read the element's text as JSON in client code. Nested arbitrary Python values require application-specific serialization.

### Register application tags and filters

A `TemplateLibrary` holds native Blood callbacks. The view must register it explicitly before rendering. Templates cannot import arbitrary code.

```blood
priv fn greet(args: [str]) -> Option<str> {
    if args.len() != 1 { return .None }
    let who = args[0].clone()
    .Some("Hi $who")
}

priv fn greeting_page() -> str fails { TemplateError } {
    let lib = TemplateLibrary.new()
    lib.tag("hello", greet)
    let engine = Templates.new()
    engine.register("display", move lib)
    engine.add("greeting", "{% load hello from display %}{% hello name %}")
    let ctx = Context.new()
    ctx.set("name", "Jo & Sam")
    engine.render("greeting", ctx)?
}
```

This renders `Hi Jo &amp; Sam`. A regular tag receives resolved string values and may use `as name` to assign the result. For source tokens, pass `true` as the third argument to `lib.tag`. Both variants escape output by default. A filter registered with `lib.filter` receives a `TemplateItem` and a slice of zero or one argument. Return `.None` to reject the call or `.Some(item)` with the transformed result. Only set `safe` on output that is safe as HTML.

Use `{% load display %}` for the whole library, or `{% load hello separator from display %}` to select names. Put load tags before use in each source, including included templates. Re-registering a library invalidates the parsed template cache. See the [callback tests](../framework/template_library_tests.blood) for filters, escaping, nested templates and missing names. Python decorators and context-aware Python tags require native adapters.

Pass `FilterArguments { required: 1, maximum: 1 }` as the third argument of `lib.filter` to require a filter operand, or use `maximum: 0` to reject operands. The template syntax accepts at most one operand.

Use `lib.indexed_tag` for a callback that also receives its invocation number as the first argument. Numbering starts at zero for each node and each render. A repeated include shares state within its call site. Use `lib.validate_tag(name, callback)` to validate the raw argument string during compilation and return `.Some(message)` on failure.

### Expose a read-only object

Applications can expose a controlled set of computed fields with `Context.set_object`. The resolver receives an application-chosen owner, one name and the lookup phase. Lookup tries `.Item` first, then `.Attribute` on `.Missing`. The `.Display` phase requests the object's own representation. A resolver can return a scalar, a child owner, or a method. The engine invokes only zero-argument methods. It skips unreachable operands of `and` and `or`. A silent lookup failure uses the context's missing value. An explicit `.Raised` propagates to the caller.

```blood
priv fn person_field(id: str, member: str, step: TemplateAccess) -> TemplateLookup {
    if step == .Attribute && member == "id" {
        return .Value(TemplateItem { text: id.clone() })
    }
    .Missing
}

priv fn person_page() -> str fails { TemplateError } {
    let ctx = Context.new()
    ctx.set_object("person", person_field, "A&B")
    render_template("{{ person.id }}", ctx)?
}
```

Treat this resolver as an allowlist. It should expose only values that the current viewer may read. Keep calls free of side effects. For a full example see the [object and scope tests](../framework/template_grammar_tests.blood).

### Select random entries and generate sample text

The `random` filter chooses a scalar sequence entry or a Unicode character. For sample text use `{% lorem 5 w %}`, `{% lorem 2 p %}` or `{% lorem 3 b random %}` for words, HTML paragraphs or plain paragraphs. The optional `random` flag skips the standard opening. Counts are limited to 65,536 words or 512 paragraphs.

Pure renders are deterministic. Set `ctx.random_seed` for repeatable output or call `ctx.randomize()?` once per request with the `std.sys.Random` capability to vary selections between requests. These choices are for presentation. Keep secrets and authorization decisions outside templates.

### Cache fragments between requests

```blood
let store = TemplateFragments.new()
let engine = Templates.new()
engine.add("card", "{% load cache %}{% cache 60 card user_id language %}{{ body }}{% endcache %}")
let ctx = Context.new()
ctx.set("user_id", "17")
ctx.set("language", "en")
ctx.set("body", "Current summary")
let page = engine.render_cached("card", ctx, mut store, 1000)?
```

Pass a consistent clock in whole seconds as the last argument. Keep the store between calls, and include every dimension affecting visibility in the key. A cached fragment may contain private content. Never share it between users with different permissions. `None` skips expiry until `store.clear()` or eviction. This local store clears at 128 entries and bypasses bodies over 128 KiB and keys over 64 KiB. Plain `render` has no cross-request cache. Use `store.register("template_fragments")` to configure a preferred namespace for the cache tag. Select another registered namespace explicitly with `using="default"` or `using=backend`. All names share the local store and its eviction limit.

This is a subset of Django's template language. There is no live Python object traversal, custom Python tag library or lazy queryset evaluation. Tags and filters with the same name can support fewer arguments. Rendering errors use `TemplateError.Syntax`, `.Missing`, `.UnknownFilter`, `.IsDirectory`, `.Lookup(reason)` or `.Limit`. Limits include 16 inheritance levels, 48 nested render levels, 500,000 evaluation steps and 8 MiB of rendered output.

### Inspect tokens and expressions

`template_lex(source, true)` returns text, variable, block and comment tokens with one-based lines and half-open Unicode character offsets. Omit the debug flag to skip position tracking. `template_expression("article.section|upper")?` validates an isolated expression. Call `expr.resolve(ctx)?` to obtain a `TemplateItem` before final HTML escaping. Use the regular renderer for HTML output. The [coverage tests](../framework/template_coverage_tests.blood) exercise Unicode positions, stable sorting and cache invalidation.

### Inspect errors

Use `engine.check_template(key)` to validate one source without resolving its includes. Use `engine.render_checked(key, ctx)` to obtain a `TemplateDiagnostic` on failure. Its fields include the failure category, source name, one-based line number and a message. The category distinguishes missing templates, invalid syntax, unpacking errors, lookup failures, missing request data, library validation and limits. Some errors use a generic diagnostic. Avoid returning internal template names or errors in a public response.

### Rebuild the Django template tests

The [generator](../compatibility/port_templates.py) reads Django 5.2.20 test source with Python's AST parser. It preserves literal templates, input values, safe string markers, assertion values and exact upstream method names. It translates direct filter assertions, `@setup` render tests, selected loader tests, locale scopes and error assertions. For `assertRaisesMessage` cases the native test checks the failure category and the same required message substring. The generated steps preserve cache warmups and branches on `string_if_invalid`. Each `@setup` render assertion runs six times, once cold and once cached in each of the default, invalid-variable and debug modes. Running the committed Blood tests requires no Python runtime.

Run from the project root in WSL with the verified Django source at `~/.cache/briar/django-source/django-5.2.20`, or supply `--source /path/to/django-5.2.20/tests/template_tests`.

```sh
python3 compatibility/port_templates.py --audit /tmp/briar-template-audit.csv
python3 compatibility/port_templates.py --check
(cd framework && blood test --frozen template_django_tests.blood)
```

The audit lists all 1,441 upstream template methods. The generator supplies 1,228 passing methods, including 726 of 746 syntax tests and 442 of 453 filter tests. The lexer mixin runs in both debug and normal mode within its native method. Every currently translatable candidate passes, so the explicit `PENDING` set is empty. The generator maps declared custom libraries and selected Python objects to test-only native callbacks. Language metadata and translation fixtures come from the pinned Django source. The date fixtures use a fixed reference clock and timezone offsets. Filesystem tests retain the upstream folder layout and bytes in Blood’s in-memory filesystem. Another 31 filter and syntax methods need more support for Python fixtures, values, decorators or assertions. These include NumPy arrays, Python class behavior, debug output, nested generator reentry and node representations. Another 182 methods are outside this generator. See the [complete port report](porting.md) for additional handwritten cases. To inspect all literal cases, including any future pending cases, pass `--candidates --output /tmp/template_candidates.blood`. The generator never runs tests to decide which cases to emit. Review exclusions manually as support improves.

## Validate and display a form

```blood
let form = Form.new()
form.add(FormField { name: "name", label: "Name", max_length: 80 })
form.add(FormField { name: "seats", kind: .Integer, min_value: 1, max_value: 8 })
if req.method == .Post {
    form.bind(req.post.entries())
    if form.is_valid() {
        let seats = form.cleaned("seats")
        // Save the validated value and redirect on success.
    }
}
let ctx = Context.new()
ctx.set("csrf_token", req.csrf_token)
ctx.set("fields", form.render())
let body = render_template(r#"<form method="post">{% csrf_token %}{{ fields|safe }}<button>Save</button></form>"#, ctx)?
return add_csrf_cookie(page(200, move body), req.csrf_secret)
```

Only the field renderer's generated markup is marked safe. The label, hint, input value and validation message have already been escaped. The CSRF tag emits the hidden input when the view sets a token. The view still needs to send a matching CSRF cookie. The HTTP gateway checks the submission before calling a view.

* `Form.for_fields(model, ["title", "author"])` derives an explicit list of editable fields from a model. Prefer this allowlist for public forms. `Form.for_model(model)` exposes every declared model field.
* `form.initial(pairs)` fills in an unbound change form. `bind` accepts declared fields only, taking the last submitted value for each. `form.values()` returns an empty list if validation failed.
* `form.add_error(name, message)` adds a business-rule error. An empty field name displays a form-wide error. `form.errors(name)` returns one message per field.
* Supported widgets are text, textarea, integer, checkbox, password, email, hidden input, single select and ISO date. Password values are never echoed. A select's choices are `(value, label)` pairs.
* Form integers normalize decimal input and optional digit separators. Database-backed integers enforce signed 64-bit bounds. Generated foreign keys require a positive integer. Check that the selected row exists and belongs to the caller before saving. Handle uniqueness, nullability and database errors in the view. Empty strings do not automatically become SQL NULL.

## Edit several rows with a formset

A [formset](../framework/formset.blood) repeats the same fields, validates a group of rows together and keeps each row's original index after sorting. Use a distinct prefix for each group on a page. Supply the same initial records on GET and POST.

```blood
let choice = Form.new()
choice.add(FormField { name: "text", max_length: 200 })
let group = FormSet.new(choice, FormSetOptions {
    prefix: "choices", min_num: 1, max_num: 8, absolute_max: 12,
    extra: 1, can_delete: true, can_order: true,
})?
group.initial([[("text", "Tea")], [("text", "Coffee")]])?
if req.method == .Post {
    group.bind(req.post.entries())
    if group.is_valid() {
        let rows = group.cleaned_rows()
        let removed = group.deleted_indices()
        // Check authorization and save the complete change in one transaction.
    }
}
ctx.set("choices", group.render())
```

In the surrounding POST form include `{% csrf_token %}{{ choices|safe }}`. Use `safe` only with the HTML produced by `group.render()`. This includes the hidden management fields. For custom layouts, render `group.management_form()` once, followed by `group.render_row(i)` for each index from zero up to `group.form_count()`. Render group errors separately in a custom layout.

* **Counts.** `choices-TOTAL_FORMS` and `choices-INITIAL_FORMS` must each occur once as unsigned decimal integers. The initial count must match the server's records. Optional `MIN_NUM_FORMS` and `MAX_NUM_FORMS` are display hints. Posted hints cannot override server limits.
* **Limits.** `min_num` counts nonempty, nondeleted rows. `max_num` counts every nondeleted row, including blank extras. The defaults are 0 and 1,000. The separate `absolute_max` defaults to 2,000 and caps allocation before processing submitted rows. Configure it between `max_num` and 10,000. The gateway's total field and byte limits apply independently.
* **Dynamic additions.** Place `group.empty_form()` inside an inert HTML `<template>`. When adding a row, replace `__prefix__` with the current `TOTAL_FORMS` value and increment that counter. Keep existing indices stable. Mark removals with the row's `DELETE` checkbox when enabled. Setting `can_delete_extra` to false restricts deletion controls to initial rows.
* **Validation.** `group.field_error(i, "text")` gives a row's field error. Use `group.add_error(i, "text", message)` for business rules and `group.add_non_form_error(message)` for a problem spanning the group. Read group errors with `group.non_form_errors()`. Check `is_valid()` again after adding errors.
* **Results.** Invalid groups return empty change lists. Valid `cleaned_rows()` omit unchanged extra rows and deletions. Each result includes `index`, `initial`, `changed`, optional `order` and cleaned `values`. Numeric `ORDER` inputs sort ascending with ties in original order and empty order values last. `deleted_indices()` lists only existing rows.

The formset expects trusted server-side field definitions and reserves `ORDER` and `DELETE`. It does not load or persist database objects. An index identifies a position in the initial rows, never proof of permission or record identity. Recheck access and guard against concurrent edits before writing. See the [formset tests](../framework/formset_tests.blood) for concrete submissions.

## Receive a file

Use `method="post" enctype="multipart/form-data"` and include `{% csrf_token %}`. Text fields are in `req.post.entries()` and files are in `req.files`. A file carries its field name, sanitized display name, supplied media type and raw bytes.

```blood
for file in req.files {
    if file.field == "attachment" {
        let key = file.save("/srv/briar/private-uploads")?
        // Link the key to its authorized owner in application data.
    }
}
```

The application's private directory must be trusted, writable by the service and outside public static roots. The storage layer generates a random 48-character hex key and uses exclusive creation with POSIX mode 0600. It ignores the filename when choosing a path. Use `read_upload(root, key, max_bytes)?` and `delete_upload(root, key)?` after authorizing access. Implement a content policy and quotas in the application. Neither the name nor the declared MIME type proves the content is safe.

The default gateway buffers up to 1 MiB per body and accepts up to 1,000 parts. Each part's headers must fit within 1 KiB. [Multipart parsing](web.md#reading-the-request-body) supports MIME base64 file and field transfer encoding. File bytes stay in memory until explicitly saved. Nested multiparts and streaming to disk remain unsupported.

## Serve application assets

Register each public asset under a relative key. Trusted application code chooses the local source paths. HTTP requests only look up entries already in memory.

```blood
let files = StaticFiles.new()
files.add("site.css", "text/css; charset=utf-8", "body { color: green }")?
files.load("images/logo.png", "assets/logo.png")?
let copied = files.collectstatic("/srv/briar/static")?
```

In a GET or HEAD handler call `files.serve("/static/site.css", if_none_match)` with the request's `If-None-Match` header, or an empty string when absent. You can also pass the registry key `site.css`. The response contains a content-based ETag. A matching strong or weak tag, or a wildcard, returns 304 with an empty body. The HTTP transport suppresses HEAD bodies. A template can refer to an asset using `{% static 'site.css' %}`.

* `add` accepts bytes or text. `load` infers the MIME type from the public key's extension and defaults to a 16 MiB limit per asset. Reload the manifest to reflect changes on disk.
* Use ASCII letters, digits, hyphens, underscores and dots in path segments. Hidden files, empty segments, parent directories, aliases differing only by case and Windows device names are rejected.
* `collectstatic` is an API for a trusted build directory. It creates missing directories and replaces individual registered files atomically. It leaves unrelated entries intact. It does not prune, fingerprint URLs, compress files, or watch for changes. Keep this directory separate from uploads and untrusted writers.

## Translate labels and display messages

```blood
let language = select_language(req.language, ["en", "fr"], "en")
let catalog = Catalog.new()
catalog.add("fr", "Vote", "Voter")
catalog.add("fr", "%(n)s vote", "%(n)s voix")
catalog.add("fr", "%(n)s votes", "%(n)s voix")
catalog.set_rule("fr", .ZeroOrOne)
ctx.localize(catalog, language)
ctx.set_int("count", 2)
```

```html
{% load i18n %}
<button>{% translate 'Vote' %}</button>
{% blocktranslate count n=count %}{{ n }} vote{% plural %}{{ n }} votes{% endblocktranslate %}
```

Add a contextual translation with `catalog.add_context("fr", ContextMessage { context: "month", id: "May", translation: "mai" })` and use `{% translate "May" context "month" %}`. Block translations support `with`, `count`, `context`, `trimmed` and `asvar`. Invalid placeholders fall back to the original message. The `get_language_info` tags and `language_name` filters use Django’s language metadata. Register `LanguageInfo` records with `catalog.language` to customize names and text direction or populate `get_available_languages`. Use `{% language 'fr' %}...{% endlanguage %}` to switch languages locally.

For multiple plural forms, contextual translations, GNU gettext `.mo` files and request language selection, see [Translation catalogs](catalogs.md). The simple `catalog.add` interface above uses two source forms. Translation does not perform timezone conversion.

Use `Messages.new()` and `messages.add(.Success, "Saved")` for a flash message. Persist `messages.encode()` in application-managed session data before redirecting. On the next request restore it with `Messages.decode(raw)?`, call `messages.drain(mut ctx)` and persist the emptied queue. Render with `{% for m in messages %}<p class="{{ m.tags }}">{{ m }}</p>{% endfor %}`. Avoid overwriting unrelated session data.

## Tests

Run `blood test --frozen` from the framework directory. See the [rendering cases](../framework/template_tests.blood), [URL tags](../framework/template_urls_tests.blood), [locale and message cases](../framework/template_i18n_tests.blood), [form cases](../framework/forms_tests.blood), [upload cases](../framework/upload_tests.blood) and [static file cases](../framework/static_tests.blood).

## Trusted and lazy values

`HtmlValue` carries ordinary text and optional callbacks for lazy resolution and HTML output. `mark_safe` preserves a custom HTML renderer. With `ctx.set_lazy`, regular interpolation uses that renderer, while `force_escape` escapes the underlying text. A transform such as `upper` cannot inherit the original HTML callback. Combining two values with `concat` keeps the safety marker only if both operands are marked safe.

Use `HtmlFormatter` for reusable formatters. `html_safe` requires the formatter to supply its own plain representation and rejects a conflicting HTML callback. A formatter, an HTML callback, and a translated message explicitly marked safe all opt out of ordinary HTML escaping. Reserve them for trusted application code and trusted catalogs. `Context.set_message` escapes translated values by default.
