# Remaining Django comparisons

The [ordered parity plan](parity-plan.md) maps the 3,386 original gaps to 12 feature areas. The [tracing](runtime-tracing.md), [GIS runtime](gis-runtime.md), [Oracle](oracle.md) and [Firebird and ClickHouse](../thirdparty/README.md) comparisons bring that cohort to 3,302 named adaptations and 84 open definitions. Production readiness has separate requirements.

[Review every open definition](../compatibility/audits/remaining-review.csv). The table joins the pinned Django 5.2.20 source to the observed baseline results, the relevant condition or behavior, and any consuming test methods. [The combined report](../compatibility/reports/combined-outstanding.csv) also gives the current Blood marker. Run `python3 scripts/check_remaining.py` to verify the two lists agree and named parents have verified core or GIS tests. A parent link grants no additional credit.

The register distinguishes **consumed definitions**, **unconditional skips**, **expected failures** and **unresolved comparisons**. Each row gives the source, evidence, reason, reviewer status and conditions for rechecking it. Pending independent review indicates that no maintainer approval has been recorded. The strict gate still counts every row. The automatic review makes no exclusion or production decision.

Use `python3 scripts/check_remaining.py --archive /path/to/django.tar.gz` for source verification. It requires the exact locked Django release. It compares declaration lines and decorators, checks that the unconditional overrides are empty, verifies the expected failures and traces the GIS decorator to five credited tests. For other consumed definitions it checks the listed parent results. A person still needs to confirm that the behavior of each helper is exercised by its declared consumers.

| Open group | Definitions | Evidence and missing work |
| --- | ---: | --- |
| GIS | 2 | One Oracle union tolerance disagreement and a decorator factory remain open. |
| Unconditional skips | 5 | The original test methods are empty and always skipped by Django. |
| Discovery and expected failures | 77 | Seventy definitions participate in other tests. Seven are expected failures in Django. |
| **Total** | **84** | These groups are disjoint. |

## Spatial cases

The [main GIS suite](gis.md), [MySQL profile](database-versions.md), [PostGIS suite](postgis.md) and [GDAL 3.10 profile](../gdal39/README.md) cover different methods. Four spatial cases have paired [Oracle results](oracle.md). The fifth expects Houston and Forney. The original failed on XE 21.3, where the [Blood probe](../oracle/probes/union_tests.blood) retained Houston and Dallas. On Oracle Free 23.9 the same method failed again in Django, release and ASan. Keep this disagreement separate from infrastructure failures such as ORA-13199 during large polygon reads.

The [GIS runtime suite](gis-runtime.md) covers seven definitions across 13 original executions. One separate entry is a decorator factory. Its five consumers already have their own results.

## Skipped methods

* [Firebird and ClickHouse](../thirdparty/README.md) supply three capability combinations absent from the bundled backend profiles. Their passing originals and native comparisons are tracked separately from the five unconditional skips.
* Five unconditional skips include four cookie session overrides and a sentinel. Preserve the skip until the upstream behavior or an agreed equivalent is specified.

The constraint column in the source review describes the condition inferred from the pinned test and backend code. The baseline PostgreSQL records preserve outcomes without reason text. Do not infer a live PostgreSQL error message from the recorded SQLite reason.

## Discovery

The [discovery report](../compatibility/reports/discovery.csv) classifies definitions by their location in the original source. Thirty-one runner fixtures, 30 nested definitions, eight other class members and one module function map to 50 distinct consuming tests. The [runtime replay](consumers.md) also checks the five GIS parents and compares eight nested runner outcomes. Some are deliberate failures used to test the runner. Counting the helpers as additional standalone successes would inflate the result. Three consuming tests were strengthened during this review. See [model callbacks, descriptors and template lookup](typed-lookups.md).

The seven remaining expected failures have no successful original result. The [expected failure replay](expected-failures.md) verifies the original exception, failing method and SQLSTATE where present. It checks seven native diagnostics separately. None receives a passing method label.

## Release decision

The [strict check](../scripts/postgres_report.py) also tracks [14 names sharing seven test bodies](../compatibility/reports/repeated-bodies.csv) outside the open list. The [independent comparisons](control-pairs.md) replay those 14 originals and compare seven additional inputs without changing the count. Matching source syntax helps the reviewer assess those pairs. It cannot establish that their assertions cover every application behavior. The [verification guide](verification-scope.md) lists operational limits. The [public application review](application-surface.md), [spatial project](spatial-project.md), [Oracle consumer](oracle.md#use-the-public-driver-in-a-generated-project), [runtime experiment](worker-pool-experiment.md) and [local rollback drill](operations.md#rehearse-a-compatible-binary-rollback) are separate evidence. Keep this development build off public services.
