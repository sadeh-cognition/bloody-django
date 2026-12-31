# URL reversing

Use `reverse` for an optional path. Use `reverse_url` for query parameters, fragment, script prefix, application selection or errors describing rejected patterns. The resolver scans matching routes in reverse registration order. Request dispatch still checks registrations in their original order.

```blood
let children = [briar.re_path("entry",r"^posts/(?P<slug>[\w-]+)/$",[.Get])]
let routes: Vec<briar.Route> = []
briar.include_app(mut routes,"/news/",children,"blog","public")?
let options = briar.ReverseOptions {
    kwargs: [("slug","one-two")],
    parameters: [("q",.Scalar(.Text("a b")))],
    fragment: .Some("start"),
}
assert briar.reverse_url(routes,"blog:entry",options)? == "/news/posts/one-two/?q=a+b#start"
```

## Arguments and quoting

Use either `args` or `kwargs`. Values are strings. An extra keyword must match its configured default. When reversing a resolved route whose defaults override a captured value, pass `match_info.captured.items()` to restore the original path.

* Pass a `QueryDict` as `query` to preserve repeated values grouped by key. The optional `parameters` sequence follows it, in pair order, using [typed URL parameters](choice-utilities.md). Use a list or tuple to repeat the name for each element. Bytes retain their original octets.
* Supply an unescaped absolute `script_prefix`. The default is `/`. The empty string gives a path relative to the application root. The URL encoder quotes path values once and replaces a second leading slash produced by regex arguments with `%2F`.
* A fragment is appended literally. `.Some("")` adds a final `#`. The default omits the delimiter.
* A `LazyUrl` stores a route name and options. `render(routes)?` resolves against the routes passed at use time. `resolve(routes)?` resolves the application path without its prefix, query or fragment. `absolute(routes,req)?` uses the request origin.

## Application and instance names

`include_app` accepts an application name and an optional instance namespace. The instance defaults to the application name. `include_regex` accepts a regular expression prefix and regex children, including captures in the prefix. Use `include` or `include_app` for converter routes.

In the example, `public:entry` selects the exact instance. `blog:entry` selects an instance of the blog application. When several instances are installed, `current_app` chooses a matching namespace. Otherwise the application name itself takes precedence over the last registered instance. In nested registrations the enclosing namespaces must also match. Read `Resolution.namespace()`, `app_name` and `url_name` separately to inspect a match.

## Regular expressions

The optional fourth argument to `re_path` supplies an explicit reverse template. Without one, Briar derives candidate paths from the expression, validates substitutions using the matcher and quotes only the resulting path. It supports named and positional captures, nested and optional groups, character classes, common quantifiers, named backreferences and lookarounds. The normal matcher uses Unicode semantics. The fallback for backreferences and lookarounds is the regex package's bounded byte-oriented PCRE engine. Register only trusted patterns.

Automatic reversal is intentionally bounded to expressions of 4,096 bytes, 32 levels of noncapturing groups and 64 candidate plans. Alternation outside a capture, exotic escapes, unsupported constructs or expansion limits can prevent automatic reversal. The [Django table](../framework/url_regex_tests.blood) exercises 92 combinations in a single test. [Namespace cases](../framework/url_namespaces_tests.blood) cover nested and repeated registrations.

## Request paths and redirects

`WebRequest.get_full_path()` quotes the current path and keeps the original query. Set the optional `path_info` if a mount needs a different path for `get_full_path_info()`. Omitting the location in `build_absolute_uri()` preserves the current path, including dot segments. Supplying a relative reference such as `.Some("../download/")` normalizes the path against the request directory.

`redirect_url` accepts a route name or a trusted destination. It uses [response redirect checks](responses.md). A URL supplied to `build_absolute_uri` can replace the origin. Neither function authorizes return destinations. Validate user-provided redirects with `url_has_allowed_host_and_scheme` and the application's explicit allowed hosts.
