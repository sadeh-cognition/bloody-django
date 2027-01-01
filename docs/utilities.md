# HTML and text utilities

Use these helpers directly in the `briar` namespace. The examples below assume the same namespace as the framework.

For calendar and numeric output, see [date formatting, time zones and number formatting](utils.md).

## Format a fragment

```blood
let fragment = format_html("<strong>{name}</strong> {}", [
    HtmlValue { text: "<i>new</i>", safe: true },
    HtmlValue { name: "name", text: "Tea & Coffee" },
])?
assert fragment == "<strong>Tea &amp; Coffee</strong> <i>new</i>"
```

Keep the format string under application control. Use `HtmlValue` for text arguments. Its optional `resolve` callback runs when the text is needed. Set `safe` only for trusted HTML. The result is a Blood string. Template contexts escape it again unless the application explicitly uses `ctx.set_safe`.

`format_html` supports named slots, automatic or numbered positions and doubled literal braces. Mixing automatic and numbered positions raises `TemplateError.Syntax`. Missing values raise `TemplateError.Missing`. The output limit is 8 MiB. `format_html_join` accepts a separator, a format and rows of arguments. It conditionally escapes the separator too.

| Helper | Use |
| --- | --- |
| `escape` | Always HTML-escape text, including quotes. |
| `conditional_escape` | Respect an explicit trust marker. |
| `escapejs` | Escape a quoted JavaScript string value. Avoid using it for arbitrary script source. |
| `linebreaks` | Turn line breaks into paragraphs and breaks. Pass `true` for automatic HTML escaping of user text. |
| `strip_spaces_between_tags` | Remove ASCII whitespace between adjacent tags while keeping outer spaces. |
| `smart_urlquote` | Quote URL components. Validate the destination and scheme separately. |
| `json_script` | Emit a JSON script element with an optional escaped ID. |

`ScriptData.String` takes one `HtmlValue`. `ScriptData.Object` takes a list of named string values. `ScriptData.Encoded` accepts a source string and an application-owned encoder returning valid JSON.

## Text and sample data

`normalize_newlines`, `smart_split`, `phone2numeric`, `wrap`, `truncate_words`, `unescape_string_literal` and `get_valid_filename` take an `HtmlValue` so they can resolve deferred text. Their output is plain text. The filename helper removes unsupported characters and rejects empty names, `.` and `..`. Choose a storage root independently and check for collisions.

`get_text_list` joins items with a conjunction and supports Arabic punctuation. `slugify` accepts a plain string. It folds common Latin accents in ASCII mode or keeps Unicode letters and digits when `allow_unicode` is true. Its normalization covers fewer cases than Python's Unicode normalization.

`lorem_words`, `lorem_sentence` and `lorem_paragraphs` use the template engine's word list. Pass a seed to vary the output. The default is reproducible.

## Calendar intervals

```blood
let start = midnight(std.time.parse_date("2022-01-01")?)
let end = midnight(std.time.parse_date("2022-03-31")?)
assert timesince(start, end)? == "2 months, 4 weeks"
assert timeuntil(end, start, 1)? == "2 months"
```

Provide civil dates and times in the same time zone. `timesince` and `timeuntil` take an explicit reference clock. Use `midnight` to promote a date. The optional depth defaults to two consecutive units. Depth zero raises `IntervalError.InvalidDepth`. Counts and units are joined by a nonbreaking space. Named time zone rules and automatic timezone conversion are outside this helper.

## Terminal colors

```blood
let palette = parse_color_setting("dark;error=red/blue,bold") ?? fail TemplateError.Syntax
let message = palette.style("error", "Invalid input")
```

Parsing supports `dark`, `light`, `nocolor` and semicolon-separated role overrides. A later palette resets earlier changes. A disabled palette returns `.None`. Use `colorize` to provide foreground, background and effects directly. These helpers add ANSI codes. They do not strip existing control characters supplied by the caller.

## Ordered collections

`OrderedSet.new<str>(["a","b","a"])` keeps one entry per distinct value in first-insertion order. Use `add`, `discard`, `remove`, `contains` or `values`. A reverse cursor owns a snapshot. This implementation scans a vector and suits short lists.

`CaseInsensitiveMapping.new([("Accept","text/html")])` builds an immutable string mapping. Key lookup ignores case. Repeated keys retain their original position and most recent spelling. Use `keys`, `items` or `dict` to enumerate the values.

```blood
let values = briar.MultiValueDict.new<str>()
values.appendlist("tags","writing")
values.appendlist("tags","science")
assert values.get("tags") == .Some("science")
assert values.getlist("tags") == ["writing","science"]
values.setlist("empty",[])
assert values.contains("empty")
assert values.require("empty") == .Ok(.None)
```

`getlist` returns an independent copy. Use `setlist` to replace an entire group, `set` for a single value and `update` or `extend` to append. `require` distinguishes a missing key from an empty group. `lists` preserves key insertion order. Values in one dictionary share a single Blood type.

## Verification

Run the following command from the framework directory.

```sh
blood test --frozen --engine native utils_text*_tests.blood utils_html*_tests.blood
```

The test files port 66 named Django 5.2.20 methods. The slugify case is marked as related because it also checks Python-specific string interning upstream. Three extra native tests exercise formatting failures, escaping boundaries and role overrides.

## URL, feed and compression helpers

For redirect destinations use `redirect_target_allowed`. The Django utility `url_has_allowed_host_and_scheme` accepts a URL containing user information only if the entire authority, including the user information, matches an explicit list entry. Authentication and language redirects use the stricter function.

`FeedStylesheet.lazy` accepts a `LazyObject` that returns the stylesheet URL. Rendering resolves it once and derives the media type from the resolved URL. An empty feed's `latest_post_date` uses UTC, including when a frozen `ZoneContext` has `use_tz` disabled.

`compress_sequence` batches small inputs in 64 KiB blocks. It returns a sequence of gzip members. Use `GzipSequence.feed` followed by `finish` for streaming. Receivers must support concatenated members. Existing HTTP compression policies are unchanged.

## Deferred string formatting

Use `format_lazy` with a literal `.Text` or a translatable `.Message`. Pass the current `Translator` to `render`. The result is plain text. Escape it in the target output context.

```blood
let env = LazyFormatBindings.new()
let line = format_lazy(.Text("{0[project]} / {name}"),[.Mapping("labels")],[("name",.Text("issue"))])
env.set("labels","project",.Text("April"))
assert line.render(tr,env)? == "April / issue"
env.set("labels","project",.Text("May"))
assert line.render(tr,env)? == "May / issue"
```

Fields support automatic or numbered positions, keyword names and up to 64 nested sequence or mapping indexes. Full Python format specifications and arbitrary attribute access remain unsupported.
