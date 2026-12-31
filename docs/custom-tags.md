# Custom template tags

A `TemplateLibrary` can register ordinary positional handlers with `tag`, expression filters with `filter`, and richer calls with `custom_tag`. Load the library in every template that uses it. Only register handlers supplied by trusted application code.

## A block tag

```blood
namespace app

fn panel(call: briar.TagCall) -> briar.TagOutput {
    let title = call.argument("title") ?? return .Error(.Syntax)
    let heading = briar.HtmlValue { text: title.text.clone() }
    let html = briar.format_html("<section><h2>{}</h2>{}</section>", [heading, call.content.clone()]) catch {
        error => return .Error(error),
    }
    .Html(move html)
}

fn pages() -> briar.Templates {
    let display = briar.TemplateLibrary.new()
    display.custom_tag(briar.TagDefinition {
        name: "panel",
        handle: panel,
        kind: .Block,
        parameters: [
            briar.TagParameter { name: "content" },
            briar.TagParameter { name: "title", keyword_only: true },
        ],
    })
    let engine = briar.Templates.new()
    engine.register("display", move display)
    engine.add("page", "{% load panel from display %}{% panel title=heading %}{{ body }}{% endpanel %}")
    engine
}
```

Use `.Text(output)` for ordinary text. The renderer escapes that value according to the current autoescape setting. `.Html(markup)` is an explicit trust decision. The block's `call.content` already contains the rendered child output, including any effects of autoescape settings inside the block. The example uses `format_html` to preserve this content and escape the supplied heading. Applications must still validate URL schemes and other non-HTML contexts separately.

## Arguments and scope

- `.Simple` is the default. `.Block` captures rendered children up to `end<name>` or the supplied `end_name`. Both support `as variable` and preserve the returned value's safety when assigned.
- Declare `context` first for `takes_context: true`. Access caller variables with `call.lookup("field")` and propagate any template error through `.Error(error)`. This includes lazy requests for a CSRF token. With context disabled, lookups return `None`. Block tags declare `content` immediately after the optional `context` parameter.
- Named arguments accept positional and keyword input. Set `keyword_only` or a `fallback: .Some(TemplateItem { ... })` for optional parameters. `variadic` puts extra positional values in `call.extra`. `keywords` collects extra keyword pairs in source order in `call.keywords`. The compiler checks required arguments, duplicate values, ordering and the tag's implicit parameters.
- `library.custom_tag(definition, "alias")` and `TagRegistration { name: "alias" }.apply(mut library, definition)` export a handler under another name. `library.definition("alias")` preserves the handler's own name, documentation and application attributes. A later load of the same symbol affects subsequent compiled calls.

## Inclusion tags

Set `kind: .Inclusion("card.html")` and return `.Include(move row)` with a `Record`. The template renders with those fields in a separate context. It inherits the current escaping, CSRF state, localization flag, catalog, routing and static configuration. Caller variables and template inheritance state stay private to the calling render. `.Loaded(template)` uses the template's origin name in the active engine, so register its source in that engine. Loaded handles do not capture another engine's data.

## Diagnostics and conditions

`engine.inspect_source(source)?` compiles without invoking render handlers. `engine.inspect(key)?` uses the cached document when available. Both return `TemplateInspection`. `info.find(.Variable)` lists variables at all nesting depths and `info.find(.Block, "for")` lists loop nodes. Each entry has a line, depth, contents and optional tag name. Closing delimiters and branch separators are omitted. These are source-order snapshots, not a mutable Python node graph.

`TemplateCondition.parse("enabled and color|lower in colors")?` produces a reusable condition for evaluation with `condition.eval(ctx)?`. `TemplateCondition.compile` also accepts typed `ConditionTerm` values, including literal lists. Literal strings stay data. Only `.Expression` and source passed to `parse` are template expressions. Compiled predicates support built-in filters, short-circuit evaluation and comparison operators. The standalone parser limits input to 128 terms and 48 levels of operator recursion. Template rendering uses the existing conditional evaluator with shared membership and comparison behavior. Unsupported right operands make both `in` and `not in` false.

## Scope of verification

The native tests use the fixtures and assertions from Django 5.2.20 `template_tests.test_custom`, plus selected `test_library`, `test_nodelist`, `test_base`, `test_parser` and `test_smartif` methods. Registration tests cover exported names through typed Blood declarations. Python module discovery, decorator introspection, deferred annotations, function identity and dynamic registration errors are outside that mapping. The API uses declared parameters and typed callback results. It does not expose a Python parser object or import code from templates.
