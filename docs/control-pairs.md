# Review of shared Blood test bodies

The [original seven pairs](../compatibility/audits/shared-5083def.csv) covered 14 names with seven shared bodies at `5083def`. All 14 revised tests keep their original assertions and add behavior that distinguishes them. The [pair checker](../compatibility/control_pairs.py) verifies the locked upstream ASTs, the historical file and all current replacement bodies. Reusing an old body on just one member fails the [ordinary duplicate review](../scripts/repeated_bodies.py). The [current report](../compatibility/reports/repeated-bodies.csv) tracks newly detected repeats independently. No extra Django definition is counted.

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
and zero additional credit. Any missing test, reference skip, retired body
or unmatched result fails the run.

For a separate diagnostic add `--probe-slice` with a fresh report directory.
This substitutes a slice of a five-element list for the two upstream
methods' custom filter. It exposed a sequence bug on revision `6416647`.
Django selected three entries while Blood retained all five. This extra
input goes beyond the original pair. The [sequence regression tests](../framework/template_slice_tests.blood)
now cover language lists, tuples, records, reverse steps and escaping. All
four failed before the change. The extended control selected the same
three items as Django in uncached release and ASan after the fix. Run both
control profiles when checking a new template build.

## Distinct sensitivity of the 14 Blood tests

Run `BLOOD_JOBS=2 nice -n 8 python3 -B scripts/check_pair_mutations.py --reports /tmp/briar-pair-mutations` with a new report directory. The [negative controls](../scripts/check_pair_mutations.py) take the 14 original names from the [5083def audit](../compatibility/audits/shared-5083def.csv). They preserve the selected native tests and helpers, exclude unrelated tests and alter implementation code only in temporary copies. Each group of changes runs against all 14 tests.

| Pair | First group of changes | Second group of changes |
| --- | --- | --- |
| Renderer | A factory takes precedence over a supplied renderer. | The instance's template is lost in the absence of a factory. |
| Language metadata | All languages are treated as left-to-right. | Spaces disappear from a quoted filter argument. |
| Date and datetime | The German format list is disabled. | The US parser rejects valid leap days. |
| Time | The Dutch format list is disabled. | The clock parser rejects fractional seconds. |
| Signal | The sender filter is bypassed. | A receiver error stops robust delivery. |
| Manual primary key | A matching row is returned without applying update defaults. | A newly inserted row is reported as an update. |

The expected outcome is 14 passes in each unmodified build, then seven specific assertion failures in each altered release build. The two failure sets are disjoint. The script finds the unique assertion inside the prepared test or named template helper and checks the exact diagnostic, including the file and line. A failure at an identical guard in a different test is rejected. A generic exception, timeout, skipped test or compiler refusal fails verification. `summary.json` records input and raw report digests with zero additional parity credit. These grouped changes test whether the two members respond differently. They do not prove that each change in isolation has the same effect.
