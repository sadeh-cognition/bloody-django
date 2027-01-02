# Django 5.2.20 parity plan

For the latest results, see the [live gap register](remaining.md) and [runtime tracing checks](runtime-tracing.md). The tables below preserve the planning baseline.

Run `python3 scripts/review_dashboard.py /path/to/new/review` in a verified checkout. Expand **Original 3,386 gaps** for current totals by feature, including the reason each definition remains open. Download `plan-methods.csv` for current source locations and `plan-progress.csv` for dependencies, checks and totals. The [frozen method list](../compatibility/audits/plan-baseline.csv) projects method and reference outcomes from the original combined open list at `e977d0a`. The [feature assignments](../compatibility/audits/plan-features.csv) use the directories below. Each method must map to exactly one named comparison or one open definition. Repeated bodies remain flagged in the named count.

**Start two investigations now.** Prototype recoverable assertion frames and live locals in Blood, then check warning attribution and object lifetimes. In parallel, prepare a disposable Oracle 19–22 environment with Spatial. These two dependencies determine whether 55 definitions can be paired. The rest of the review can proceed while they are being resolved.

The [original 3,386 definitions](https://github.com/sadeh-cognition/bloody-django/blob/e977d0a/compatibility/reports/combined-outstanding.csv) are the scope of this plan. At [1c09a84](https://github.com/sadeh-cognition/bloody-django/tree/1c09a84), **3,245 have named Blood adaptations and 141 remain open**. Across Django, the corresponding totals are 16,661 named and 141 open out of 16,802 definitions. A name and a passing run are evidence for one comparison. Full feature parity also requires checking what applications can actually do.

## 1. Freeze the evidence before changing behavior

Work from a clean revision. Preserve the tracked linker input and the fingerprint check. Keep Django 5.2.20 and the original SQLite and PostgreSQL inventories fixed. Record compiler, dependencies, operating system, database and driver versions, source digests and raw logs for each new run.

| Original reference result | Original gaps | Now named | Open |
| --- | ---: | ---: | ---: |
| Passed on SQLite or PostgreSQL | 2,115 | 2,112 | 3 |
| Skipped on both | 518 | 470 | 48 |
| Unobserved on both | 746 | 663 | 83 |
| Expected failure without a pass | 7 | 0 | 7 |
| **Total** | **3,386** | **3,245** | **141** |

Join the earlier CSV to the current dashboard's `named-adaptations.csv` and `open-methods.csv` by the full defining method name. Require one match, identical upstream location and no duplicates. Keep all inherited executions in the evidence. Count their defining method once.

**Audit the count before using it.** Of 1,448 original placeholders pending at the baseline, 1,445 now have adaptations. The three left are the tracing cases below. Of 1,159 repeated-helper findings pending then, 1,098 now have adaptations and 61 are open. Those findings already occur in the 3,386. The [14 names sharing seven bodies](../compatibility/reports/repeated-bodies.csv) are outside the 3,386. Review them separately because they also block the strict check.

## 2. Resolve the 141 open definitions

This table assigns each open definition once by its main blocker. The next table groups the same methods by product area. Never add the tables together. Use [the source review](../compatibility/audits/remaining-review.csv) for each method's constraint and parent links.

| Order | Work | Count | Dependency and acceptance check |
| --- | --- | ---: | --- |
| 1a | Classify helpers and fixtures | 71 | Run source discovery. Trace 31 runner fixtures, 30 nested definitions, eight other class members and one module function to the 49 original consumers and the [additional duration test](consumers.md). Check the GIS decorator factory through its five `FuncTestMixinTests` consumers. Change the behavior in a temporary copy and confirm the right parent fails. Preserve intended child failures. No extra pass for a helper. |
| 1b | Preserve unconditional skips | 5 | Verify the four signed-cookie overrides in that backend and the skipped fixture sentinel through its zero-query wrapper. Keep the upstream skip reason and check adjacent executable behavior. |
| 1c | Reproduce expected failures | 7 | Record the original failure mode for one inheritance query, three PostgreSQL array tests, two exclusion queries and signed-cookie expiry. Add separate regressions for desired behavior. Investigate any unexpected pass before changing status. |
| 2a | Prove native tracing | 3 | For JSON and message assertions, capture a real failed assertion, filter runner frames and compare the surviving frame count and name. For lazy construction, observe live locals, chain an existing hook and restore it. The pinned Blood 0.0.26 recorder stops at the failed leaf. A native observer is needed. |
| 2b | Prove GIS runtime semantics | 7 | Reproduce three warning call sites, subclass preservation, GeoIP reader lifetime and two pointer/destructor cases. Pair each with a native observation on the same fixtures. The seven diagnostic Python successes alone remain unpaired. |
| 3a | Exercise missing database capabilities | 3 | Find profiles without temporal subtraction, without window functions, and with row locking but no NOWAIT. Prove the capability flags, then compare the real exceptions. Keep simulated flag changes as negative controls. |
| 3b | Implement and verify Oracle | 40 | Build an isolated driver and schema fixture, including collation support. Cover 31 vendor-specific and nine feature-specific cases. Check connection pooling, introspection, SQL, DDL, transactions, empty strings, constraints, bulk writes and locking. Run modern python-oracledb and a separate legacy cx_Oracle profile where required. Oracle 19–22 exercises the pre-23 Boolean constraint case. Client argument checks cannot certify a server. |
| 3c | Add Oracle Spatial | 5 | After 3b connection and type handling work, exercise the four Distance and Union tolerance cases with binding and escaping plus the DWithin expression rejection. Compare returned geometries, numeric results or exact exception class with Django. PostGIS and GeoMySQL have separate evidence. |
| | **Total** | **141** | |

Start 1a–1c together. Launch 2a and Oracle provisioning at the same time. Split the seven GIS runtime probes by capability so warning attribution can share work with 2a. Run 3a independently. Start 3c once Oracle connectivity works. The [runtime notes](python-boundaries.md), [backend profiles](database-versions.md) and [GIS guide](gis.md) describe existing support. Oracle, Oracle Spatial and new runtime observers need new verification paths.

Keep the original skip, failure or helper classification until there is new evidence. For a new profile, first capture the original Django selection and result in isolation. Add a failing Blood test using the same inputs, implement the public behavior and run uncached release and AddressSanitizer builds. Compare outputs, exceptions and state changes. Reject cached, skipped, refused, duplicate or omitted results. Add checks for missing evidence, the wrong server version and a changed digest before the combined report can grant credit.

## 3. Recheck the 3,245 adaptations in dependency order

These are proposed integration dependencies. They apply to the relevant feature within each group. An unresolved Oracle case need not hold up SQLite work. Groups 3–5 can run in parallel after the common test and settings work. Groups 6 and 7 converge at HTTP. GIS can proceed alongside HTTP and authentication.

Read **Original**, **Named** and **Open** within the 3,386-method scope. Assign each of the 102 Django test directories to one group by its primary behavior. Project scaffolding under `admin_scripts` belongs to commands. Database-backed client tests follow HTTP. GIS owns its spatial tests, including Oracle Spatial.

| Order | Feature | Needs | Original | Named | Open | What to verify |
| ---: | --- | --- | ---: | ---: | ---: | --- |
| 1 | Test runner and discovery | Inventory | 248 | 198 | 50 | Run `review_discovery.py` and `runner_controls.py`. Verify selection, intentional failures, parallel results and skip counts. |
| 2 | Runtime, settings and utilities | 1 | 213 | 211 | 2 | Exercise lazy objects, settings isolation, app loading and signals. Run `watchman_ports.py` and the annotations profile. |
| 3 | Management commands and projects | 2 | 189 | 189 | 0 | Run `check_apps.py` and `cli_ports.py`. Compare project files, argument handling, exit status, stdout and stderr. |
| 4 | Databases, schema and migrations | 2 | 254 | 223 | 31 | Use `test_pg.py` on 16 and 17 and `mariadb_ports.py`. Compare catalog state, data and rollback after create, alter, inspect and reverse. |
| 5 | Files, mail, cache and static assets | 2 | 190 | 190 | 0 | Run `check_storage.py`, `check_staticfiles.py`, `smtp_comparison.py`, Redis and Memcached checks. Verify upload failures, expiry and wire formats. |
| 6 | Templates, forms and localization | 2 + 5 | 197 | 194 | 3 | Run gettext, Jinja, image, time-zone and Windows path profiles. Compare escaping, validation errors and localized output across environments. |
| 7 | Models, queries and transactions | 4 | 175 | 157 | 18 | Use database-specific runners, including older SQLite and MySQL. Check joins, NULLs, counts, locking, constraints and atomic rollback. |
| 8 | Serialization and fixtures | 5 + 7 | 19 | 18 | 1 | Run `check_serializer_data.py`, `check_fixture_compression.py` and YAML round trips. Check keys, relationships and invalid input. |
| 9 | HTTP, views and test clients | 6 + 7 | 228 | 222 | 6 | Run `check_route_segments.py`, `check_multivalue.py` and `check_comparisons.py`. Compare headers, redirects, disconnects and database effects in both worker modes. |
| 10 | Geospatial and raster | 7 | 643 | 630 | 13 | Run `gis_ports.py`, `postgis_ports.py`, `geomysql_ports.py` and `gdal39_ports.py`. Compare coordinates, reference systems, raster bands and migrations. |
| 11 | Authentication, sessions and messages | 5 + 9 | 299 | 288 | 11 | Run `check_accounts.py` and `check_account_interop.py`. Exercise denied access, login, credential changes, logout and expiry across two sessions. |
| 12 | Admin sites, widgets and docs | 3 + 8 + 11 | 731 | 725 | 6 | Run browser fixtures, `changelist_ports.py`, `popup_smoke.py` and `doc_ports.py`. Verify staff permissions, formsets, filters, action rollback and stored rows. |
| | **Total** | | **3,386** | **3,245** | **141** | |

**Review priority within each group.** First revisit the 1,133 named methods whose original inventories showed no pass. Verify the [supplemental environment](reference-replay.md) that enabled each method. Then check the 2,112 named methods with an original pass. Review historical placeholder replacements first within each set, starting with permissions, persisted writes and rollback. Compare setup, inputs, subclass, settings, failure paths and assertions. A useful negative control changes one relevant behavior, demonstrates a failing assertion, restores the code and confirms the test passes. Reopen any mismatched method.

Review the seven shared-body pairs in parallel. Cover renderer arguments, language information, three date/time input pairs, robust signal dispatch and manual primary-key conflicts. Compare effective fixtures and inherited behavior. Preserve evidence when upstream cases genuinely coincide. Renaming variables or adding meaningless assertions would only disguise duplication.

## 4. Check the application surface and make the parity decision

For each group, compare the [product coverage table](coverage.md) with the actual public API and its [documented limits](verification-scope.md). Record the Django entry point, Blood entry point, supported configuration and a representative application test. Include gaps outside the method list, such as project discovery, middleware ordering, streaming, model inheritance and integrations available only through optional adapters. Verify the combined application independently of its isolated adapters.

Use a generated project to migrate related models, import fixtures, sign in, submit a localized form with an upload, deny an unauthorized change, perform an authorized admin edit, trigger an error and roll back. Restart and compare persisted state, HTTP responses and rendered output with the Django reference. Repeat on each claimed backend and worker profile. Include a separate spatial project where GIS is claimed.

**Two results must stay visible.** The current strict check requires zero open definitions and zero repeated-body names. With genuine helpers, unconditional skips and expected failures, a literal all-green result may be impossible for Django 5.2.20. Preserve that check. Maintain a separate applicability register with the reason, source, consuming test, evidence, reviewer and recheck trigger for each exception. An approved exception earns no passing test. A missing runtime or database remains unresolved. Claim parity only for a stated scope after its applicable methods, public APIs and application workflows pass and all differences are disclosed.

### Verification commands

For the inventory and source audit, run from a clean Git checkout under Linux or WSL. Set `DJANGO_ARCHIVE` to the pinned Django 5.2.20 source tarball. Use new output paths for each run.

~~~sh
review=$(mktemp -d)
python3 scripts/check_remaining.py --archive "$DJANGO_ARCHIVE"
python3 scripts/review_discovery.py --archive "$DJANGO_ARCHIVE"
python3 scripts/review_matches.py --archive "$DJANGO_ARCHIVE" --output "$review/pairs.csv"
python3 scripts/review_dashboard.py "$review/dashboard"
python3 scripts/postgres_report.py --require-complete
~~~

The last command is expected to fail at this checkpoint. The other commands validate records and source mappings. For fresh execution after changes, follow [the build instructions](../README.md) and [optional dependencies](optional-ports.md), update the source review for changed labels, and run these separately.

~~~sh
bash scripts/verify.sh --postgres --gettext --browser
python3 scripts/check_remaining.py
python3 scripts/postgres_report.py --require-complete
~~~

The [verification script](../scripts/verify.sh) supplies the paths, environments and flags for the area checks. Both `--postgres` and `--gettext` are needed to refresh the combined reports. Add the new profile runners before using the workflow to certify them. The runner negative controls use `python3 scripts/runner_controls.py framework "$review/runner"` in a prepared checkout.

## Production readiness is a separate decision

Keep a release record keyed by commit, binary digest, target platform and configuration. Use the same candidate throughout. Never count an operational result as a Django port or a parity percentage as deployment approval.

| Evidence | What exists at this checkpoint | What still needs to pass |
| --- | --- | --- |
| Runtime stability | [A standalone worker exit leak](verification-scope.md#async-cache-investigation) reproduced on Blood 0.0.26 and 0.0.30. | Resolve the 112-byte report or demonstrate an effective mitigation. Repeat the threaded and deterministic controls and focused sanitizer runs. A clean retry alone cannot close an intermittent issue. |
| Security | Account, cookie and loopback HTTPS checks exist. | Obtain independent review of authentication, secrets, session lifecycle, proxy trust, uploads and dependencies. If the pre-`348baec` key helper was used, rotate affected keys, remove old fallbacks and invalidate dependent sessions and tokens. |
| Reliability and capacity | Local load, restart, recovery and package checks cover development scenarios. | Set targets for latency, errors, resource use, data loss and recovery time before testing. Run sustained load, overload, failure, backup restoration and rollback on the intended infrastructure. Compare acknowledged writes with stored data. |
| Release and operations | The Linux package has isolated startup and generated-project checks. | Verify the candidate digest, migrations, monitoring, alerts, incident procedures and rollback with the responsible operator. Record release approval separately. |

Use `bash scripts/verify.sh --postgres --gettext --browser --edge --load --all-sanitizers` for local diagnostic evidence, then `python3 scripts/check_blood_pool.py "$review/pool" --jobs 10 --attempts 12000` for a separate process-exit probe. Save failures and retries. After refreshing the benchmark for the same binary, run `python3 scripts/package.py`, `python3 scripts/check_package.py dist/briar-0.4.0-linux-x86_64.tar.gz` and [deployment procedures](operations.md) on the candidate. A release decision remains open until the target-specific evidence is complete.


### Reproduce the feature totals

Group by the first component of the original method name. The counts in parentheses give the original number of definitions per Django test directory. Each directory appears once.

| Order | Django test directories |
| ---: | --- |
| 1 | `test_runner` (104), `test_runner_apps` (31), `test_utils` (113) |
| 2 | `apps` (3), `check_framework` (6), `decorators` (6), `deprecation` (1), `logging_tests` (3), `settings_tests` (6), `utils_tests` (188) |
| 3 | `admin_scripts` (149), `dbshell` (5), `shell` (24), `user_commands` (11) |
| 4 | `backends` (164), `db_utils` (1), `indexes` (2), `inspectdb` (1), `migrations` (45), `model_indexes` (2), `schema` (39) |
| 5 | `cache` (57), `file_storage` (41), `file_uploads` (7), `files` (17), `mail` (48), `staticfiles_tests` (20) |
| 6 | `forms_tests` (28), `i18n` (109), `template_backends` (10), `template_tests` (16), `timezones` (28), `validation` (5), `validators` (1) |
| 7 | `aggregation_regress` (5), `annotations` (3), `basic` (3), `bulk_create` (7), `constraints` (4), `custom_lookups` (4), `custom_managers` (1), `custom_pk` (1), `dates` (1), `db_functions` (8), `delete` (1), `delete_regress` (1), `expressions` (3), `expressions_case` (1), `expressions_window` (4), `field_defaults` (2), `filtered_relation` (1), `generic_relations` (3), `generic_relations_regress` (1), `get_or_create` (2), `invalid_models_tests` (17), `lookup` (6), `managers_regress` (1), `many_to_many` (1), `many_to_one` (1), `model_fields` (36), `model_forms` (1), `model_inheritance_regress` (1), `model_meta` (1), `model_options` (4), `model_regress` (2), `postgres_tests` (7), `prefetch_related` (1), `proxy_models` (1), `queries` (20), `select_for_update` (11), `transaction_hooks` (1), `transactions` (2), `update` (5) |
| 8 | `composite_pk` (1), `fixtures` (1), `fixtures_regress` (2), `serializers` (15) |
| 9 | `asgi` (11), `async` (3), `generic_views` (12), `httpwrappers` (2), `middleware_exceptions` (13), `requests_tests` (3), `servers` (26), `shortcuts` (1), `test_client` (20), `test_client_regress` (9), `urlpatterns` (4), `urlpatterns_reverse` (11), `view_tests` (113) |
| 10 | `gis_tests` (643) |
| 11 | `auth_tests` (268), `messages_tests` (16), `sessions_tests` (15) |
| 12 | `admin_changelist` (68), `admin_checks` (48), `admin_docs` (49), `admin_inlines` (79), `admin_utils` (44), `admin_views` (378), `admin_widgets` (30), `modeladmin` (35) |
