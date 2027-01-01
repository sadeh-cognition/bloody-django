# Localized URLs

Use `I18nPatterns` to combine ordinary routes, translated paths, translated
regular expressions, includes and language-prefixed groups. The catalog holds
the original pattern as a message ID. Keep the same capture names and types
in every translation. Route expressions and catalogs are trusted project code.

```blood
let catalog = Catalog.new()
catalog.add("nl","users/","gebruikers/")
catalog.add("nl","profile/","profiel/")
let urls = I18nPatterns {
    languages: LanguagePolicy.new(["en","nl"],"en"),
    catalog,
    patterns: [
        .Plain(route("health","health/",[.Get])),
        .Prefixed([
            .Translated(route("users","users/",[.Get])),
            .TranslatedInclude("profile/","account",[
                .Plain(route("detail","<int:id>/",[.Get])),
            ]),
        ]),
    ],
}
assert urls.reverse("health","nl")? == .Some("/health/")
assert urls.reverse("users","nl")? == .Some("/nl/gebruikers/")
assert urls.reverse("account:detail","nl",[("id","3")])? == .Some("/nl/profiel/3/")
assert urls.translate_url("/en/users/?page=2#top","nl","en")? == "/nl/gebruikers/?page=2#top"
```

Only `.Prefixed` introduces a language path component. It belongs at the
root. Set `prefix_default_language: false` to omit the default language from
those routes. With `LanguagePolicy.disabled()` no translation or prefix
is added. An empty language argument to `routes` or `reverse` uses the
configured language code verbatim. Request negotiation can fall back to a
supported base language.

`urls.routes(code)?` returns the ordinary Briar route table for one
language, ready for `resolve` and `reverse_url`. Use `match_info.captured`
to retain original URL arguments when defaults override values passed to
the view. `translate_url` resolves the original URL under the active
language and reverses the matched name and arguments under a target
language. On a missing match or failed reversal it returns the original URL.
It preserves the authority supplied in absolute URLs. Validate redirect
destinations separately.

## Requests and responses

The gateway normally matches a route before calling `Site.respond`. Mount
the locale router in `Site.patterns` with
`LocaleMiddleware.gateway_patterns()` and let the middleware resolve
each request against its own localized table. Put more specific unrelated
routes first if the site has them. Set `Settings.append_slash` to false
when the locale middleware owns slash redirects.

```blood
let middleware = LocaleMiddleware { urls }
let request = req.clone()
let response = if middleware.route_request(mut request)? is .Some(early) {
    early.clone()
} else {
    serve_view(request)
}
middleware.process_response(request,move response)?
```

Here `serve_view` is the application's handler, which receives the
resolved `match_info` and negotiated `language`. An early result skips
that handler. Pass both outcomes through `process_response`. For a pure
function accepting a `WebRequest` and returning an `http.Response`,
`middleware.dispatch(req,serve_view)?` performs these steps in order.
Handle `I18nPatternError` at the site boundary. The optional last argument
to these methods overrides the URL configuration for one request.

The language prefix takes priority over cookies and weighted
`Accept-Language` headers. Without a prefix, a configuration that omits
the default prefix selects the default language. Ordinary URL configurations
without language groups skip prefix detection. The response carries
`Content-Language` unless the view supplied one. The middleware appends
`Accept-Language` to `Vary` on unprefixed responses and also adds
`Cookie` on language redirects. Explicitly prefixed pages retain the
view's existing cache variation.

Missing prefixes are added only when the localized path resolves. The
middleware checks a trailing slash in the same pass, preserves the query
string, and respects a trusted mount encoded in `path` and `path_info`.
Set `permanent_redirect: true` for permanent language redirects or
`append_slash: false` to disable slash suggestions.

## Templates

```blood
let ctx = Context.new()
ctx.set_i18n_patterns(urls,"en")
let source = "{% load i18n %}{% language 'nl' %}{% url 'users' %}{% endlanguage %}"
assert render_template(source,ctx)? == "/nl/gebruikers/"
```

Language blocks can use context variables. URL tags accept positional or
named arguments. `ctx.translate_url(url,target)?` reads the current
language without changing it. Calling `ctx.set_routes(routes)` switches
back to a fixed table. All locale state is scoped to a request or template
context.

## Tested scope

The native tests use the three compiled translation catalogs from Django
5.2.20's `tests/i18n/patterns`, embedded with SHA-256 digests. They exercise
the same 43 test methods, including real gateway dispatch, cookie
negotiation, redirects, header checks and recorded template contexts.

Route expansion uses Briar's existing converters and regex engine. Includes
support slash-delimited literal prefixes and the existing regex-include
subset for expression-only children. Prefix groups cannot be nested.
Applications provide their own trusted mount metadata and view callbacks.
