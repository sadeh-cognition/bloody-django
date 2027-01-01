# Django reference results

The reference run on 31 December 2026 used Django 5.2.20, CPython 3.12.13 and the default SQLite test settings under Ubuntu 24.04 in WSL. [The runner](../compatibility/upstream.py) used the source archive pinned in [uv.lock](../compatibility/uv.lock), verified its SHA-256 digest and checked the [Django license](../compatibility/LICENSE.Django). The environment contained Django's core Linux dependencies, asgiref 3.14.0 and sqlparse 0.6.1.

## Upstream Python suite

Run from the project root on Linux or WSL.

```sh
cd compatibility
uv run --locked python upstream.py --full
```

The [source inventory](../compatibility/reports/django-tests.csv) links to 16,802 source methods and generated cases in 818 Python files. The [comparison guide](../compatibility/README.md#find-more-django-cases) explains why that count differs from runtime discovery.

The following excerpt retains the runner's discovery and execution totals. Discovery reported 18,207 tests. The final execution summary reported 18,205, including 1,931 skips and five expected failures. The command exited successfully.

```text
Found 18207 test(s).
System check identified no issues (17 silenced).
Ran 18205 tests in 646.626s

OK (skipped=1931, expected failures=5)
```

The [instrumented SQLite run](../compatibility/README.md#map-the-full-sqlite-run-to-source-methods) repeated the suite with four processes in 220.542 seconds. It had the same totals and reproduced the committed runtime CSV byte for byte. The [collector](../compatibility/runtime_sqlite.py) recorded 16,274 passing concrete methods, 1,926 skipped methods and five expected failures. A fixture-level skip was recorded separately. Django counts skip events, which may include multiple subtests in one method. Each concrete pass maps to an inventory entry, with 14,674 distinct entries passing after accounting for inheritance. All 7,347 named ports also have an exact passing runtime label in this run.

This run establishes a baseline for Django itself. The [Django test runner](https://docs.djangoproject.com/en/5.2/internals/contributing/writing-code/unit-tests/) uses Django's Python classes and database infrastructure. Its results cannot be counted as Blood test passes. The JavaScript suite, alternative database servers and optional integrations were outside this run.

## Full PostgreSQL reference runs

The [optional runner](../compatibility/README.md#compare-sqlite-and-postgresql-test-discovery) ran Django with four processes on two disposable PostgreSQL servers. Each run executed 18,205 tests. PostgreSQL 16 finished in 215.825 seconds and PostgreSQL 17 in 206.566 seconds. Both succeeded with 1,111 skip events and seven expected failures. The collector recorded 17,092 passing cases, 1,106 skipped methods, seven expected failures and one fixture skip in each file. The files were identical, with SHA-256 `65ecbd7ce073d6787425be2ec6cf4a6fa4affdf912a7c2679c8cd39cd05d445e`.

Compared to SQLite, 923 skips and one expected failure became passes. Another 106 passes became skips, and three skips became expected failures. Of the 7,347 named ports verified against Django on SQLite, 20 reference methods were skipped by PostgreSQL. Those cover database-specific collation, NULL behavior, duration extraction, rounding, generated columns, JSON containment, time zone handling and window ranges. The [cross-backend report](porting.md#what-ran-in-django) counts each source definition once. These numbers measure Django's Python implementations. The native adapter has its own narrower PostgreSQL checks.

## Native verification

Use [the method review](porting.md) for the current inventory, including incomplete and unreviewed cases. The [mapping](../compatibility/reports/port-status.csv) and [native summary](../compatibility/reports/native.json) describe a specific tested snapshot. Check that the summary matches your checkout before quoting the counts.

```sh
python3 scripts/port_report.py --check-doc
python3 scripts/port_report.py --require-complete
```

The first command checks source fingerprints, reference labels, native verdict totals and documentation. Run `bash scripts/verify.sh` on Linux to regenerate stale evidence. The second command fails while any method is partial, unreviewed or missing. A passing run of matching test names still requires a review of the inputs, assertions and observable behavior. CI uploads the compatibility artifact only after successful verification and package checks.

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

## Linux development build for 0.4.0

The components of `bash scripts/verify.sh --browser --postgres --edge --load` were exercised locally. The build, upstream, application, database and load checks were run in separate processes using copies of the verified sources. The generated Notebook project passed its two native tests, 28 additional [public API tests](../scripts/consumer_tests.blood) and real HTTP checks for submitting, listing and opening a note, a schema rollback and an upgrade. An offline SQLite backup restored Polls to another file. The harness compared rows, checked foreign keys and integrity, then restarted the server on the restored file. The PostgreSQL adapter and 123 original Django set-operation, aggregation and decimal field tests passed on disposable PostgreSQL 16 and 17 instances. The six tests skipped by Django on SQLite are counted separately as partial ports in the default report. The storage test verified file permissions, replacement, collision handling, link rejection and cleanup on a private Linux filesystem. The [static files check](../scripts/check_staticfiles.py) exercised collection, manifest-based template rendering and refusal of links on a private filesystem. The [mail test](../scripts/check_mail.py) checked a seven-part message with an independent Python MIME parser. It recovered a Unicode filename, the original binary attachment bytes and the forwarded message, and verified that the blind recipient appeared only in the envelope. The worker-pool run repeated all 65 Polls comparisons with four workers and 16 concurrent votes.

The member account test checked login, denial of administrator access, site and CLI password changes, both session cookies after a credential change, activation, deactivation, logout, denylist enforcement and restart. The [loopback HTTPS test](../scripts/check_deployment.py) exercised Nginx with certificate verification, HSTS, canonical host enforcement, CSRF, secure cookies, rate limiting, liveness, readiness, missing and incompatible database files, a backend outage and recovery of committed data.

The [interrupted-write test](../scripts/check_recovery.py) ran five trials against disposable databases. Each trial stopped a backend with four requests outstanding and then checked liveness, readiness, the displayed vote count, a new vote, foreign keys and integrity. Every acknowledged write persisted. The [results](../compatibility/reports/recovery.json) distinguish interrupted requests whose final status the client could not determine. Simulated process loss is a narrower test than power or disk failure.

A separate [user systemd recovery drill](../scripts/check_supervision.py) ran the Linux build on loopback with the example service's two-second restart delay. After one acknowledged vote the test killed the backend. A different process became ready on the same port after 2.299 seconds. Both the earlier vote and a second vote after restart were present. The integrity and foreign key checks passed. The system-wide service, proxy and operating-system sandbox were outside this drill.

The [two-minute mixed workload](../compatibility/reports/load.json) ran six clients against four workers. It checked 12,045 requests, including 1,505 successful votes and 1,505 expected CSRF denials. All 1,505 votes persisted. Integrity checks and restart passed. Median latency was 30.22 ms, p95 was 147.03 ms and p99 was 246.67 ms. Other build and test work ran concurrently on the same host. This was a bounded exercise, without production traffic or fault injection during a transaction.

Across 122 server samples, resident memory went from 7,952 to 14,616 KiB with a high-water mark of 14,960 KiB. File descriptors went from 7 to 7 and peaked at 20. Thread counts started at 7 and ended at 7. A short run cannot distinguish allocator warmup from slower memory growth.

The Linux x86-64 binary had SHA-256 `fb9c9507c85187e0e58a0faee383fc8a8c290ee547495d9849bf67596b2bbad9`. The [local timing report](benchmark.json) and workload report identify the same executable.

## Extended local workload

The same local executable served 188,596 requests from 12 clients using 4 workers over 720.06 seconds. The client confirmed 23,575 writes and expected 23,573 CSRF denials. After restart the database held exactly 23,575 votes and passed integrity checks. Median latency was 23.40 ms, with 95% of requests finishing within 102.36 ms. The host was also compiling tests. Use these results to check correctness under concurrency. Measure performance separately on the deployment hardware.

Run the extended workload on a disposable database with the built Polls executable.

```sh
python3 scripts/check_load.py --seconds 720 --clients 12 --report /tmp/briar-workload.json
```

## Local smoke benchmark

The [benchmark](../compatibility/benchmark.py) used four concurrent clients, 150 timed requests per route in each round and five warmups. Each round reversed server order. Median request latency in milliseconds is shown below.

| Route | Blood round 1 | Django round 1 | Blood round 2 | Django round 2 |
| --- | ---: | ---: | ---: | ---: |
| Poll list | 11.84 | 22.13 | 9.12 | 27.90 |
| Poll detail | 13.71 | 29.32 | 12.20 | 31.20 |
| Vote | 196.54 | 83.50 | 183.64 | 64.93 |

The timings include connection setup, the client, the native HTTP reactor or Django’s threaded WSGI server, and synchronous database writes. Vote latency varied substantially between rounds. Investigate file-backed writes and contention before using this build for a write-heavy service. The host was shared with other work. These results cannot establish capacity for another environment.
