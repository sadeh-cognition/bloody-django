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

## Hidden differences in the runner fixtures

The older core tests for loader patterns and debug SQL use simplified fixture catalogs. Their original assertions on the count or duration heading can pass even when the wrong case runs. The [additional comparisons](../runnerchecks/loader_tests.blood) preserve the nested module and exercise both real and invalid labels through the public runner.

| Input | Observation checked on both sides |
| --- | --- |
| The sample tests package and its shortened method label | The real case belongs to `sample.tests.tests`. The shortened label reports `_FailedTest.Test`. The loader patterns survive both selections. |
| The duration label and its shortened debug SQL variant | The complete path runs two passing cases. The short form reports `_FailedTest.SimpleCase1`, one error and a duration heading. |
| Four failure fixtures | The exact nested case and outcome are compared. Failure, error and unexpected success add one to the total. An expected failure adds zero. |

Blood uses an explicit catalog. Its loader retains the full unresolved path. The comparison projects the first missing component for the two known package prefixes. The two APIs retain different error messages. Blood callbacks explicitly return outcomes and model the expected-failure marker around integer comparisons. Automatic Python package imports, exception classification, doctest discovery and the identity of every callback still need review. The register keeps every helper open.
