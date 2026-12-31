# Translation catalogs

Use a `Catalog` to share translations between [templates](templates.md), application code and request-local translators. A catalog can combine direct entries, typed plural tables and compiled GNU gettext files. The framework includes Django 5.2.20 language names, aliases and text directions. Supply the actual translations for your application.

## Loading compiled gettext files

Compile your PO files into the usual `locale/<locale>/LC_MESSAGES/<domain>.mo` layout. Use trusted configuration for directory names. For an application with `locale/fr/LC_MESSAGES/django.mo` and `locale/fr_CA/LC_MESSAGES/django.mo`, run this code at startup with the `std.sys.Fs` capability.

```blood
let catalog = Catalog.new()
let paths = LocalePaths {
    paths: ["locale"],
    apps: ["polls/locale", "accounts/locale"],
    base: ["shared/locale"],
}
let loaded = catalog.load_paths(paths, ["fr-CA", "de"])?
catalog.set_fallback("en")
```

`loaded` counts imported files. Missing files are skipped. A read or parse error aborts the whole batch and leaves the existing catalog unchanged. To require a particular file, use `catalog.load_mo_file("fr", path)?`. To load embedded data without a filesystem capability, use `catalog.load_mo("fr", bytes)?`. The default domain is `django`. Set `LocalePaths.domain` to another ASCII name containing letters, digits, underscores or hyphens.

Within a locale the first directory of `paths` wins, followed by the remaining paths, then `apps` and `base` in their declared order. Later calls to `load_mo` or `install` can override individual entries. Direct `catalog.add` and `catalog.add_context` entries have highest priority in that locale. Lookups try the requested locale, special aliases such as `zh-my` to `zh-hans`, and less specific language variants. A configured fallback is skipped for English requests so untranslated English source text survives.

## Selecting a language for a request

```blood
let policy = LanguagePolicy.new(["en", "fr", "fr-ca", "de"], "en")
let language = policy.from_request(.Some(req.clone()), true)
let translator = Translator.new(catalog, "en")
translator.activate(language)
let ctx = Context.new()
translator.bind(mut ctx)
let page = render_template("{% load i18n %}{% translate 'May' context 'month' %}", ctx)?
```

With `check_path` enabled, a language prefix such as `/fr/books/` takes priority over the `django_language` cookie, the `Accept-Language` header and the configured default. Set `policy.cookie_name` for a different cookie. Pass only installed language codes to `LanguagePolicy.new`. `LanguagePolicy.django()` enables the standard Django list. `LanguagePolicy.disabled("en")` always selects English. This policy is opt-in. The existing `select_language` helper retains its permissive weight and wildcard handling.

`parse_accept_lang_header` returns language ranges sorted by descending quality in thousandths. Malformed input returns an empty list. A header longer than 500 bytes is truncated at a complete comma boundary. `policy.supported(code, true)` disallows the last-resort choice of another regional variant. To check for compiled translations on disk, use `paths.check_for_language(.Some(code))?` before serving requests.

`translator.override(.Some("de"))` returns an independent scope. `translator.override(.None)` returns untranslated source strings. Each scope can be bound to a separate template context. No global language state is changed.

## Plurals and context

A translation layer has its own plural equation. Two files for the same language may use different equations. Typed layers can be constructed without gettext tooling.

```blood
let catalog = Catalog.new()
let french = TranslationLayer.new(2, "n > 1")?
french.add("May", "mai", "month")
french.add_plural("%(n)s seat", ["%(n)s place", "%(n)s places"], "booking")?
catalog.install("fr", move french)
let ctx = Context.new()
ctx.localize(catalog, "fr-CA")
ctx.set("total", "2")
```

```django
{% load i18n %}
{% blocktranslate context "booking" count n=total %}{{ n }} seat{% plural %}{{ n }} seats{% endblocktranslate %}
```

The result is `2 places`. The source singular is the plural lookup key. For regular code, call `catalog.ngettext(language, singular, plural, n)` or `catalog.npgettext(language, singular, plural, n, context)`. A missing contextual plural tries the non-contextual plural. A missing contextual singular returns the original string. `catalog.plural_form(language, id, index)` inspects a stored translation by index.

Template translations preserve literal percent signs using gettext’s doubled `%%` convention. The block renderer substitutes each declared variable once, keeps escaped values escaped, and falls back to the original message if translated placeholders are invalid.

## Lazy messages

```blood
let message = ngettext_lazy("Hi %(name)s, %(num)d result",
    "Hi %(name)s, %(num)d results", .Key("num"))
let text = message.format(translator, [("name", "Jo"), ("num", "4")])?
```

Use `gettext_lazy` for singular messages. `ngettext_lazy` accepts `.Fixed(n)`, `.Key("num")` or the default `.Positional` count. Both accept an optional context as their final argument. Pass the count to `message.format(translator, [], .Some(4))?` for a positional message. Percent formatting supports `%d`, `%s`, named variants and `%%`. Select `.Braces` as the final formatting argument for `{}`, `{name}`, `{{` and `}}`. Replacements are plain text and are never interpreted again. Escape the result when placing it directly in HTML.

## Boundaries and verification

- The parser accepts revision 0 MO files in either byte order with UTF-8 data. It limits each file and its aggregate decoded content to 16 MiB, each string to 1 MiB, headers to 64 KiB and tables to 100,000 records. It reads no executable code from translations.
- Plural equations accept `n`, decimal constants, parentheses, `!`, arithmetic, comparisons, `&&`, `||` and nested `?:`. Expressions are limited to 1,024 bytes, 128 instructions, depth 48 and 32 variants. Counts are nonnegative integers within signed 64-bit range. Numeric overflow, division by zero or an invalid result skips that layer on lookup.
- This module does not extract PO strings, watch files for changes, register application directories automatically, implement Python pickle, or support arbitrary Python formatting expressions. Rebuild the catalog to reload a deployment.
- From `framework` run `blood test --frozen --engine native i18n*tests.blood template*tests.blood`. The tests embed checksummed MO fixtures from Django 5.2.20. Larger catalogs are reduced to the original headers and relevant messages. See [the Django license](../compatibility/LICENSE.Django).
