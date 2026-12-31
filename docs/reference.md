# Django reference results

The reference run on 31 December 2026 used Django 5.2.20, CPython 3.12.13 and the default SQLite test settings under Ubuntu 24.04 in WSL. [The runner](../compatibility/upstream.py) used the source archive pinned in [uv.lock](../compatibility/uv.lock), verified its SHA-256 digest and checked the [Django license](../compatibility/LICENSE.Django). The environment contained Django's core Linux dependencies, asgiref 3.14.0 and sqlparse 0.6.1.

## Upstream Python suite

Run from the project root on Linux or WSL.

```sh
cd compatibility
uv run --locked python upstream.py --full
```

The [source inventory](../compatibility/reports/django-tests.csv) links to 16,660 test definitions in 812 Python files. The [comparison guide](../compatibility/README.md#find-more-django-cases) explains why that count differs from runtime discovery.

The following excerpt retains the runner's discovery and execution totals. Discovery reported 18,207 tests. The final execution summary reported 18,205, including 1,931 skips and five expected failures. The command exited successfully.

```text
Found 18207 test(s).
System check identified no issues (17 silenced).
Ran 18205 tests in 978.095s

OK (skipped=1931, expected failures=5)
```

This run establishes a baseline for Django itself. The [Django test runner](https://docs.djangoproject.com/en/5.2/internals/contributing/writing-code/unit-tests/) uses Django's Python classes and database infrastructure. Its results cannot be counted as Blood test passes. The JavaScript suite, alternative database servers and optional integrations were outside this run.

## Native tests on main

[Briar's native report](../compatibility/reports/native.json) records 1,772 passing Blood tests in release mode and the same 1,772 with AddressSanitizer. These include 1,578 named Django ports, 44 partial adaptations and 150 additional tests. Each of the 1,578 named source methods also passed in the pinned Python implementation. No skips occurred in the named Python run. A separate default upstream sample ran 483 Python tests with seven skips.

The [method review](porting.md) and [mapping](../compatibility/reports/port-status.csv) account for all 16,660 static definitions. The strict completeness check still fails on 15,082 unresolved definitions. Applicability has not been determined for all of them.

## Blood comparisons

The [compatibility harness](../compatibility/README.md) runs separate checks against the Blood project. A passing run on the same date produced the following results.

| Checks | Passed | How the result was verified |
| --- | ---: | --- |
| Query string parsing | 38 of 38 | Compare ordered pairs, keys and single or multiple values against Django and saved fixtures. |
| Polls application | 65 of 65 | Send real HTTP requests to each app. Inspect independent database files before and after restart, upgrade, rollback and reapplication. |
| Forms, formsets, pagination, templates and routes | 236 of 236 | Compute expected outputs with Django, then compile and run one Blood test per case. |
| Admin and sessions | 69 of 69 | Exercise the Blood admin independently with anonymous, ordinary, view-only and administrator accounts. |

These are 339 comparisons against Django and 69 independent admin checks. They measure selected behaviors. They do not establish full framework compatibility.

An additional browser smoke test passed using Playwright 1.66.1 and Chromium 161.0.8219.4. It covered a missing choice, successful vote, administrator sign-in, generated add and edit forms, sign-out, denial of subsequent admin access and publication of the edited question.

## Linux development build from the initial 0.2.0 archive

The components of `bash scripts/verify.sh --browser --postgres --edge --load` were exercised locally. The build, upstream, application, database and load checks were run in separate processes using copies of the verified sources. The generated Notebook project passed its two native tests, three additional [public API tests](../scripts/consumer_tests.blood) and real HTTP checks for submitting, listing and opening a note, a schema rollback and an upgrade. An offline SQLite backup restored Polls to another file. The harness compared rows, checked foreign keys and integrity, then restarted the server on the restored file. The optional PostgreSQL adapter passed on disposable PostgreSQL 16 and 17 instances. The worker-pool run repeated all 65 Polls comparisons with four workers and 16 concurrent votes.

The member account test checked login, denial of administrator access, site and CLI password changes, both session cookies after a credential change, activation, deactivation, logout, denylist enforcement and restart. The [loopback HTTPS test](../scripts/check_deployment.py) exercised Nginx with certificate verification, HSTS, canonical host enforcement, CSRF, secure cookies, rate limiting, a backend outage and recovery of committed data.

The [two-minute mixed workload](../compatibility/reports/load.json) ran six clients against four workers. It checked 26,552 requests, including 3,319 successful votes and 3,319 expected CSRF denials. All 3,319 votes persisted. Integrity checks and restart passed. Median latency was 8.82 ms, p95 was 56.21 ms and p99 was 104.22 ms. Other build and test work ran concurrently on the same host. This was a bounded exercise, without production traffic or fault injection during a transaction.

The Linux x86-64 binary had SHA-256 `7d4e413c9ec850b11c255a6ab0aa9c813ea42fcca852cf4cff32517465b88e65`. The [local timing report](benchmark.json) and workload report identify the same executable.

## Local smoke benchmark

The [benchmark](../compatibility/benchmark.py) used four concurrent clients, 150 timed requests per route in each round and five warmups. Each round reversed server order. Median request latency in milliseconds is shown below.

| Route | Blood round 1 | Django round 1 | Blood round 2 | Django round 2 |
| --- | ---: | ---: | ---: | ---: |
| Poll list | 2.19 | 15.22 | 2.01 | 16.34 |
| Poll detail | 2.48 | 25.76 | 2.36 | 23.16 |
| Vote | 48.62 | 16.56 | 48.95 | 17.78 |

Reads were faster on this Blood build, while the median vote was slower in both rounds. Vote throughput varied by round. Blood had a lower 95th-percentile latency for votes in both rounds. Each app recorded every submitted vote in the benchmark. Timings were variable. File-backed writes, connection setup and the cost of synchronous commits merit profiling. The client, native HTTP reactor and Django's threaded WSGI server contribute to these measurements, so these results cannot be generalized to other deployments.
