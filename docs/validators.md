# Reusable validators

Use `Validator.check` on a raw string or `check_value` on a `FormValue`. Success returns `None`. A failure returns a `FormIssue` with an error code and a display message. Render messages with the usual HTML escaping.

```blood
let rule = briar.Validator {
    kind: .Domain,
    accept_idna: false,
    options: briar.ValidatorOptions { code: "bad_host", message: "Invalid host %(value)s" },
}
let form = briar.Form.new()
form.add(briar.FormField { name: "host" })
form.bind_validated([("host", "example.org")], [("host", rule)])
```

`Form.bind_validated` runs the ordinary field cleaners first. It applies the supplied rules to successfully cleaned, nonempty scalar fields. It collects every additional issue, then removes invalid values from cleaned data. Fields with multiple values and uploaded files need separate validation. `Validator.check_file` checks the name of an `UploadedFile`.

## Configuring rules

- Select `.Integer`, `.Slug`, `.UnicodeSlug`, `.IntegerList`, `.NoNulls` or an IP address kind directly. Integer rules accept ASCII digits, optional minus signs where configured, and no surrounding whitespace.
- `Validator.email()` permits localhost by default. Supply an explicit allowlist to replace it. Domain and URL validation follow Django's syntactic label checks. URL rules allow HTTP, HTTPS, FTP and FTPS by default. The optional `schemes` and `max_length` settings override them. No network resolution takes place. Do separate authorization before requesting a submitted URL.
- `Validator.extensions(.Some(["jpg","png"]))` compares lowercase suffixes. An empty list denies all suffixes. `None` accepts every suffix. `Validator.image_extensions()` supplies a fixed set of common image suffixes, independent of Python's installed codecs. These checks do not inspect file contents.
- `.Minimum` and `.Maximum` compare exact decimal strings. `.Before` and `.After` compare ISO datetimes inclusively. Both datetimes must be naive or both offset-aware. `.Step` uses floating-point arithmetic with an absolute tolerance of 0.000000001 and supports an optional offset. `Validator.decimal(8,2)` limits the total digits and fractional places. The underlying form parser limits numeric input and exponent expansion.
- `.MinLength` and `.MaxLength` count Unicode code points. Set `limit` to a decimal string. `check_with_limit` obtains a bound from an application callback on each call.
- `.Regex` uses the Blood regex package. `ValidatorPattern.compile` and `FormField.compiled_regex` return a reusable matcher. `Validator.regex` creates a comparable validator from a compiled pattern's configuration. Python-specific regex extensions are outside the contract.

## Multiple errors

`ValidationError.new(message, code, params)` keeps the original message and substitutions. Combine errors with `ValidationError.list` or `ValidationError.fields`. Use `messages` for flattened text, `as_dict` for an `ErrorDict`, or `form.add_validation_error` to attach them. `equals` compares structures, including codes and parameters, without depending on dictionary insertion order. `hash` returns a stable native digest for comparison within this API.

## Dynamic controls

`ChoiceWidget` pairs a base widget with typed choices. `optgroups` exposes each original typed value alongside its rendered option. `control` produces a regular widget for use in forms. A `Null` choice has the empty HTML value.

`Widget.with_file` resolves an `InitialFile` through a caller-supplied callback before rendering a clearable file input. A missing URL hides the initial link. A failed resolver propagates `WidgetResolutionError`. Resolve URLs from trusted storage and validate their schemes. `Widget.render_checked` accepts a fallible checkbox predicate and propagates errors instead of guessing the checked state.

## Verification

The native validator test contains all 512 fixtures from Django 5.2.20 `validators.tests.TEST_DATA`, including the two URL tables, five image-extension examples and callable limits. Its datetime fixture fixes a single instant and preserves the relative offsets. Upstream runs need Pillow installed to execute the five image examples. Native tests have no Python or Pillow dependency. Two equality cases that exercise Python's `mock.ANY` dispatch are labeled `related`. Other tests cover structured errors, typed options, clearable files and fallible checkbox rendering.

The pinned SQLite baseline skips the image-dependent comparison. The entire `validators.tests.TestValidators.test_validators` method is therefore labeled `related`. A separate reference run with Django 5.2.20, CPython 3.12.13, uv 0.12.3 and Pillow 13.0.0 passed all 512 rows. To repeat it from `compatibility` with a fresh private environment, run

```sh
UV_PROJECT_ENVIRONMENT="$(mktemp -d)/venv" uv run --locked --with Pillow==13.0.0 \
  python upstream.py --archive "$HOME/.cache/briar/django-source/django.tar.gz" \
  validators.tests.TestValidators.test_validators
```
