# Validating form fields

Add rules to a `FormField` to validate its normalized string before saving. Supply per-code overrides in `error_messages`. For example, a project can restrict its public handles and reserve names for its own pages.

```blood
let form = Form.new()
form.add(FormField {
    name: "handle",
    min_length: 3,
    max_length: 32,
    rules: [
        FieldRule { kind: .Slug },
        FieldRule { kind: .Regex, pattern: "^admin", ignore_case: true,
            inverse_match: true, code: "reserved", message: "%(value)s is reserved." },
    ],
    error_messages: [
        ("required", "Choose a handle."),
        ("max_length", "Use at most %(limit_value)d characters. You entered %(show_value)d."),
    ],
})
form.bind([("handle", "Admin Space")])
assert !form.is_valid()
assert form.has_error("handle", "reserved")
assert form.error_list("handle").len() == 2
```

## Choosing a validator

- `.Integer` checks signed decimal digits. `.IntegerList` checks comma-separated unsigned digits. `.Minimum` and `.Maximum` compare signed 64-bit integers to `limit`.
- `.MinLength` and `.MaxLength` count Unicode code points. `.Slug` permits ASCII letters, digits, underscores and hyphens. `.UnicodeSlug` also permits Unicode letters and digits.
- `.Email`, `.IPv4`, `.IPv6`, `.IP` and `.Url` check syntax. The URL rule requires a scheme. A field with `kind: .Url` adds its configured scheme during normalization. Validate the destination separately before redirecting or fetching anything.
- `.Regex` uses Blood's regular expression engine. Patterns are application configuration. If compilation fails, validation fails even for an inverse match.

Use `field.extend_rules(rules)` to append a slice of configured rules. Empty optional values skip rules. A failed conversion or required check stops validation for that field. After conversion, all matching registered rules and callback validators contribute messages in order. Built-in field checks can return a single failure before the rule stage. Multiple-choice and file validation use their own paths.

`FormField.issues(raw)` returns a list of `FormIssue` values containing a code and a plain-text message. `FormField.errors(raw)` returns the messages. `FormField.error(raw)` and `FormField.validate(raw)` still report only the first problem. File fields support message overrides through `FileField.error_messages` and return a single failure from `validate` or `bind`.

## Messages and output

A rule can supply its own `code` and `message`. A field-level override for that code takes priority. Built-in codes include `required`, `invalid`, `invalid_choice`, `invalid_list`, `min_length`, `max_length`, `min_value`, `max_value`, `step_size`, `max_digits`, `max_decimal_places`, `max_whole_digits`, `invalid_extension`, and `null_characters_not_allowed`.

Supported placeholders include `%(value)s`, `%(limit_value)d`, `%(show_value)s` and `%(max)s` for decimal limits. Both `s` and `d` insert text. Rendering runs once, so placeholders inside a submitted value remain literal. Unknown markers remain unchanged. A blank override uses the default message. Avoid including submitted secrets in errors.

Call `form.add_error(name, message, code)` or `form.update_errors(name, issues)` to append errors after binding and discard the field's cleaned data. Pass an empty name for non-field errors. A subsequent bind clears the previous errors.

| Method | Result |
| --- | --- |
| `form.errors(name)` | First message, or an empty string |
| `form.error_data(name)` | All codes and messages for one field |
| `form.error_list(name)` | All messages for one field |
| `form.has_error(name, code)` | Presence of that code, or any error if the code is omitted |
| `form.error_html(name)` | Escaped HTML list for one field |
| `form.errors_as_html()` | Escaped HTML lists grouped by name |
| `form.errors_as_text()` | Plain-text bullet list |
| `form.error_json_data()` | Map of issue lists with non-field errors under `__all__` |
| `form.errors_as_json()` | Serialized issue map |

Pass `true` to either JSON method to HTML-escape the messages. Plain messages may contain user input. Display them with a text-only DOM API. Form rendering escapes messages automatically. Field ordering in grouped map output is unspecified.

`pretty_name` formats an optional field name for display. `flatatt` sorts and escapes attributes, emits true boolean flags last, and omits nulls, false flags, malformed names and event handlers. Use application-controlled attribute names and validate URL or style values separately.

## Verification

Run `blood test --frozen --engine native forms_validation_tests.blood` from `framework`. The tests cover the Django 5.2.20 error-message, validator, form and formatting cases named in the file. The file-extension placeholder example uses a configured list of extensions. It is labeled as a related test because Django uses Pillow's registered formats and a bound multipart form.
