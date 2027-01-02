# Static asset post-processing

The opt-in collector resolves references before writing the output tree.
Use it when an application needs Django-style content names. Keep the
default collector for deployments whose existing manifests use the
original fingerprint and prune policy.

```blood
let processing = StaticProcessing { modules: true }
let options = CollectOptions { manifest: true, processing: .Some(processing) }
let report = settings.collectstatic(options)?
let urls = StaticUrls { manifest: report.manifest }
urls.bind(mut context)
```

The independent `post_process_static` entry point accepts filename and
byte-vector pairs. It returns the final manifest, a map from output names
to rewritten bytes and lists of processed, unchanged and intermediate
paths. `StaticProcessLog.process` also records diagnostics. When a previous
manifest is supplied, unchanged non-adjustable files are reported
separately. The collector can still write those outputs.

Each round resolves local references against the preceding filename map
using the original bytes. CSS URLs, imports, source maps and optional
JavaScript module references are supported. Data URLs, leading fragments
and external URLs are left untouched. Cycles, missing dependencies and
invalid text fail before publication. Filesystem failures during the write
phase can still leave partial output. Use a staging directory and publish
it separately. Automatic pruning is unavailable with this option.

Django's 12-character MD5 content tags and sorted-path manifest hash
are cache identifiers. They provide no authentication. The original
collector retains its own digest and refuses to prune a tree from a
different manifest format. A configured fixed tag is the caller's
responsibility to rotate.

## Scope of verification

[37 methods](../framework/static_postprocess_tests.blood) exercise real
fixtures and expected outputs from Django 5.2.20. Verify the input files
against an extracted copy of the pinned distribution.

```sh
python3 scripts/check_static_fixtures.py "$DJANGO_SOURCE/tests" framework
cd framework
blood pkg fetch
BLOOD_NO_VERDICT_CACHE=1 blood test --frozen --engine native --release static_postprocess_tests.blood static_fingerprint_tests.blood static_pipeline_tests.blood static_manifest_tests.blood --json
```

The fixture check covers 40 inputs and 111 literal expectations.
The test cases also exercise a missing manifest entry, error propagation,
repeated processing, Unicode paths, and content after rewriting. The
rewriter recognizes the tested patterns. It is not a general JavaScript
or CSS parser. Arbitrary custom storage subclasses, custom substitution
regular expressions and every valid module syntax remain unverified.
