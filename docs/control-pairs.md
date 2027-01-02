# Review of shared Blood test bodies

Seven identical pairs of Blood test bodies cover 14 Django names in
`compatibility/reports/repeated-bodies.csv`. The independent checks below
leave the report and every parity counter unchanged. A passing run supplies
evidence for the behaviors in the table. The framework still needs review
for other inputs, fixture differences and production risks.

Use the same pinned Blood toolchain, native dependencies and Python environment
as the core and optional suites. From the repository root, run

```sh
python3 -B scripts/test_control_pairs.py
cd compatibility
uv run --locked python -B control_pairs.py --reports /tmp/briar-controls-results
```

Choose a new report directory for each run. To use a local source distribution,
append `--archive /path/to/django-5.2.20.tar.gz`. The runner checks the locked
archive digest before parsing Django source, including downloaded archives.

For each pair the runner checks the two Blood source locations and normalized
body digests against the current files. It verifies both original Django
modules, classes, method names and lines, then compares their Python syntax
trees including arguments, decorators and assertions. The comparison ignores
declaration names, docstrings, formatting and location information. Shared
syntax alone cannot establish equal runtime behavior.

The runner replays all 14 original methods in Django. It then runs seven new
experiments in Django and compares their observed outputs with seven
standalone Blood tests in a private copy of the framework runtime. Only
the new controls run in this package. The ordinary core run still needs to
execute the original Blood ports.

| Pair | Independent behavior checked |
| --- | --- |
| Renderer | A supplied renderer overrides the default factory for one form. The next form still uses the default. |
| Language metadata | A custom filter accepts a quoted argument containing a space. Czech language names preserve duplicate Persian entries and right-to-left flags. |
| Date | A localized German leap date parses and renders. Invalid leap dates and use in the wrong locale fail. |
| Date and time | A German leap date with time renders locally and in US English. Invalid input fails. |
| Time | Dutch time separators parse locally. Invalid hours and use in the wrong locale fail. |
| Signal sender | An unrelated sender is ignored. One matching delivery occurs before disconnection. |
| Manual primary key | A conflicting update rolls back while the surrounding transaction stays usable and commits a subsequent insert. |

Inspect `django.csv`, `release.json`, `asan.json` and `controls.json`. Both
native modes must execute exactly seven controls with verdict caching
disabled. The summary records the input fingerprint, observed Django values
and zero additional credit. Any missing test, reference skip, stale source
location or unmatched result fails the run.

For a separate diagnostic add `--probe-slice` with a fresh report directory.
This substitutes a slice of a five-element list for the two upstream
methods' custom filter. It exposed a sequence bug on revision `6416647`.
Django selected three entries while Blood retained all five. This extra
input goes beyond the original pair. The [sequence regression tests](../framework/template_slice_tests.blood)
now cover language lists, tuples, records, reverse steps and escaping. All
four failed before the change. The extended control selected the same
three items as Django in uncached release and ASan after the fix. Run both
control profiles when checking a new template build.
