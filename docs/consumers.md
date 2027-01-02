# What the parent tests actually execute

The [104 observations](../compatibility/audits/helper-observations.csv) connect 71 definitions to 55 passing Django parents. They cover 50 core methods under the SQLite settings and five GIS methods with SpatiaLite. The [open register](remaining.md) still gives these helpers zero independent passes.

* 28 distinct helper bodies were entered during 32 helper–parent pairs. CPython recorded 37 entries across those pairs.
* The GIS decorator factory ran five times while the module loaded. Its total appears on each linked row. Count it once for the helper.
* 42 other bodies had no recorded entry. All 31 runner fixtures were constructed at least once under the listed parents. Eight of their bodies ran, including the two SimpleCase1 methods invoked by the duration test. For the other 23, inspection or filtering of the suite can be the behavior being tested.
* Of the eight class members and one module function, five were invoked. The remaining four cover a label override, a raising base stub overridden by concrete classes, a property registry and a bound method that must stay uncalled. A zero by itself cannot establish correct behavior for any of them.

## Reproduce

Use the [GIS dependencies](gis.md), Python 3.12 and the pinned Blood toolchain. Supply a new report directory and the Django source archive listed in the compatibility lock file.

~~~sh
uv run --project compatibility --locked --extra gis python -B scripts/replay_consumers.py \
    --archive "$DJANGO_ARCHIVE" --reports /tmp/briar-consumers
~~~

The [observer](../compatibility/consumer_reference.py) uses CPython function entry events, matching the exact extracted file, first line including decorators, and function name. It counts calls while a named test is active in a serial process. It also records construction of unittest cases during Django's runner tests. That can include speculative loader objects which are subsequently discarded. The report makes no assumption that construction implies selection. Calls from subprocesses are outside this observer. Running the observer changes timing.

The [replay](../scripts/replay_consumers.py) checks every parent identity, result, observation and corresponding native source location. It rejects missing and unregistered pairs. The Blood locations refer to the regular core and GIS evidence. The replay runs three additional native comparisons against [eight observations](../runnerchecks/reference.py) from a separate Django process. It checks all native names in uncached release and AddressSanitizer builds.

## Checks for 24 callbacks and overrides

[The control matrix](../compatibility/audits/helper-controls.csv) lists the
original and altered inputs for each consumer. Run the tests in a new
directory and validate the captured report with the current source.

~~~sh
python3 scripts/helper_controls.py /tmp/briar-helper-checks
python3 scripts/helper_controls.py --verify /tmp/briar-helper-checks
~~~

Each original must pass, and each modified case must fail at the
predicted assertion. The two superuser controls change the username
response and check the stored account on the secondary database.
The query-count control adds one request inside the callback and
requires a count of three where two were expected. A failure during
the preceding standalone request cannot satisfy this check.

## Runner fixture checks

The [runner matrix](../compatibility/audits/runner-fixtures.csv) lists 31 Django fixtures and the Blood assertions that detect their removal. The 18 Django parent tests exercised 53 links. They constructed all 31 fixtures and entered eight bodies, including the two duration cases. The registered catalog uses the real nested sample package and a load hook for the factorial example. The example computes factorials from decimal digits and checks invalid, fractional and overflowing inputs. It does not interpret arbitrary Python docstrings.

A shortened dotted label now yields the first missing component in the failure ID, retains the complete requested label and reports a loader error in serial and worker execution. The suite applies the expected-failure flag to each callback result. It preserves the four distinct child outcomes, including the unexpected success. Explicit registration and typed outcomes still differ from dynamic Python imports, arbitrary decorators, exception hierarchies and Python traceback construction.

Run both controls on Linux from the repository root with the pinned Blood toolchain. Each command requires a fresh output directory.

~~~sh
BLOOD_JOBS=2 python3 -B scripts/runner_fixture_controls.py /tmp/briar-runner-omissions
BLOOD_JOBS=2 uv run --project compatibility --locked python -B scripts/runner_nested_controls.py \
    --archive "$DJANGO_ARCHIVE" --reports /tmp/briar-runner-nested
~~~

The first script copies the real parent assertions into a temporary package. Each pair retains the original catalog or removes exactly one registered case. All 31 positive controls passed. Every removal failed a direct parent assertion in release mode. The script maps each generated failure back to the original line in `assertions.csv`.

The second script replays six original parents and compares 16 helper links for the two skip classes and the nested test-runner factory. It records the body counts before and after each gate change or bypass. For the two `test_foo` checks, the parent tests permission directly. A separate invocation through the same gate records whether the body could run. The positive count must match the upstream observation. The changed count must be reached before the expected parent assertion fails. See `nested-runner.csv` in the output directory.

Both commands expect intentional failures in the private verdict. They exit successfully only when the expected positive and negative cases match exactly. These checks add no standalone Django passes.

### GIS decorator controls

Run the [GIS consumer replay](../scripts/check_gis_consumer.py) with the normal [GIS dependencies](gis.md), Python 3.12 and a fresh output directory.

~~~sh
BLOOD_JOBS=2 nice -n 8 uv run --project compatibility --locked --extra gis python -B scripts/check_gis_consumer.py \
    --archive "$DJANGO_ARCHIVE" --reports /tmp/briar-gis-consumer
~~~

The observer requires five calls to the `test_mutation` decorator factory during import and five successful original parent tests. The replay then reuses that decorator with a different callback on one method per round. It replaces the attribute change, removal of expressions, expression rename and deep list mutation in turn with Django's unchanged compiler. It also introduces the attribute change in the unchanged case. Each round must fail only the selected assertion, while the other four parents still pass.

The native workspace copies the corresponding five Blood tests and runs each alongside its altered variant. In both release and ASan the verifier requires all five originals to pass and each variant to fail at its specific assertion. It rejects skipped, cached or omitted cases, unexpected errors and compiler refusals. The altered unchanged case checks the exact mutation diagnostic before any other error can count. Inspect `gis-consumer.csv` for the declarations, callback substitutions and diagnostic sites in the generated source. This helper earns zero additional passes. The checks concern mutation during expression compilation. They do not test execution of spatial SQL.
