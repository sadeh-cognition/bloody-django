# Remaining Django comparisons

The [ordered parity plan](parity-plan.md) maps the 3,386 original gaps to 12 feature areas. The [tracing](runtime-tracing.md), [GIS runtime](gis-runtime.md), [Oracle](oracle.md) and [Firebird and ClickHouse](../thirdparty/README.md) comparisons bring that cohort to 3,302 named adaptations and 84 open definitions. Production readiness has separate requirements.

[Review every open definition](../compatibility/audits/remaining-review.csv). The table joins the pinned Django 5.2.20 source to the observed baseline results, the relevant condition or behavior, and any consuming test methods. [The combined report](../compatibility/reports/combined-outstanding.csv) also gives the current Blood marker. Run `python3 scripts/check_remaining.py` to verify the two lists agree and named parents have verified core or GIS tests. A parent link grants no additional credit.

The register distinguishes **consumed definitions**, **unconditional skips**, **expected failures** and **unresolved comparisons**. Each row gives the source, evidence, reason, reviewer status and conditions for rechecking it. Pending independent review indicates that no maintainer approval has been recorded. The strict gate still counts every row. The automatic review makes no exclusion or production decision.

Use `python3 scripts/check_remaining.py --archive /path/to/django.tar.gz` for source verification. It requires the exact locked Django release. It compares declaration lines and decorators, checks that the unconditional overrides are empty, verifies the expected failures and traces the GIS decorator to five credited tests. For other consumed definitions it checks the listed parent results. The [control report](../compatibility/audits/definition-verdicts.csv) records a positive baseline and specific detected changes for each consumed definition. Independent review of the mappings is still pending.

| Role | Count | Verified behavior | What remains |
| --- | ---: | --- | --- |
| [Consumed definitions](consumers.md) | 71 | 55 parents, 104 observed links and 76 negative controls. Every helper has at least one control. | Review the scope of each parent. These definitions have no separate successful original execution. |
| [Unconditional skips](unconditional-skips.md) | 5 | The pinned overrides have empty bodies. The skip reasons and five lifecycle controls are checked independently. | Preserve the upstream skips. |
| [Expected failures](expected-failures.md) | 7 | The reference exceptions and separate Blood diagnostics have concrete assertions. | Recheck when Django changes the expected outcome. |
| [Oracle Spatial](oracle.md#unresolved-union-tolerance) | 1 | Identical vertex observations from Django and Blood fail the required pair. | Reconcile the exact original requirement on a supported database. |
| **Total** | **84** | **All 84 are accounted for.** | **No new standalone passes.** |

Run `python3 scripts/check_dispositions.py` to reconcile the records and
`python3 scripts/check_runner_evidence.py` to verify the generated controls
and source hashes. The rejection tests cover missing and duplicated links,
wrong parents and counts, altered mutations and attempts to add pass credit.

## Spatial cases

The [main GIS suite](gis.md), [MySQL profile](database-versions.md), [PostGIS suite](postgis.md) and [GDAL 3.10 profile](../gdal39/README.md) cover different methods. Four spatial cases have paired [Oracle results](oracle.md). The fifth expects Houston and Forney. The original failed on XE 21.3, where the [Blood probe](../oracle/probes/union_tests.blood) retained Houston and Dallas. Oracle Free 23.9 and 23.26.3 also failed the assertion. The direct GEOS observation on 23.26.3 matched both Blood builds with both tested OCI client versions. Keep this disagreement separate from infrastructure failures such as ORA-13199 during large polygon reads.

The [GIS runtime suite](gis-runtime.md) covers seven definitions across 13 original executions. One separate entry is a decorator factory. Its five consumers already have their own results.

## Skipped methods

* [Firebird and ClickHouse](../thirdparty/README.md) supply three capability combinations absent from the bundled backend profiles. Their passing originals and native comparisons are tracked separately from the five unconditional skips.
* Five unconditional skips include four cookie session overrides and a sentinel. The [skip replay](unconditional-skips.md) checks the decorators and lifecycle independently.

The constraint column in the source review describes the condition inferred from the pinned test and backend code. The baseline PostgreSQL records preserve outcomes without reason text. Do not infer a live PostgreSQL error message from the recorded SQLite reason.

## Discovery

The [discovery report](../compatibility/reports/discovery.csv) classifies definitions by their location in the original source. Thirty-one runner fixtures, 30 nested definitions, eight other class members and one module function map to 50 distinct consuming tests. The [runtime replay](consumers.md) also checks the five GIS parents and compares eight nested runner outcomes. Some are deliberate failures used to test the runner. Counting the helpers as additional standalone successes would inflate the result. Three consuming tests were strengthened during this review. See [model callbacks, descriptors and template lookup](typed-lookups.md).

The seven remaining expected failures have no successful original result. The [expected failure replay](expected-failures.md) verifies the original exception, failing method and SQLSTATE where present. It checks seven native diagnostics separately. None receives a passing method label.

## Release decision

The [14 historical flags](../compatibility/audits/shared-5083def.csv) now
have [distinct assertions and mutation checks](control-pairs.md). The
[current shared-body report](../compatibility/reports/repeated-bodies.csv)
is empty. That result cannot establish equivalence for all other tests.
The [test depth screen](test-depth.md) and [application review](application-surface.md)
record further limitations.

The [strict check](../scripts/postgres_report.py) still fails on the 84
definitions above. Linux and SQLite are the local qualification target.
[External approval](operations.md#before-handling-real-traffic) is pending.
