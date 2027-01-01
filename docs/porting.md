# Django test port review

Briar 0.4.0 targets the behavior of Django 5.2.20 LTS. It remains a development build. The [coverage table](coverage.md) describes the implemented APIs. The [method report](../compatibility/reports/port-status.csv) lists every inventoried source definition with a direct link to Django, the matching Blood file and line if present, and separate Python, release and sanitizer outcomes. The [area summary](../compatibility/reports/port-areas.csv) groups the records by Django test directory.

## Reading the evidence

| Classification | Definitions | Evidence required |
| --- | ---: | --- |
| Ported | 14,673 | A named Blood adaptation, passing native tests in both configurations and a successful run of the original method under Python. |
| Partial | 2,129 | A related Blood test passes in both configurations, but some inputs, outputs, provider behavior or diagnostics differ. |
| Unreviewed | 0 | No accepted test port. This includes cases outside the current generators' capabilities, missing features and methods whose applicability still needs review. |
| Total | 16,802 | Indexed methods and generated cases across 818 source files in 208 areas. |

**2,129 entries remain unresolved.** There is no defensible count of all *applicable* methods yet. Methods can be inherited by multiple backends or depend on Python's runtime. The inventory includes them. None have been excluded wholesale. In 130 areas, `absolute_url_overrides`, `admin_autodiscover`, `admin_checks`, `admin_custom_urls`, `admin_default_site`, `admin_filters`, `admin_ordering`, `admin_registration`, `admin_scripts`, `aggregation`, `app_loading`, `asgi`, `bash_completion`, `builtin_server`, `conditional_processing`, `contenttypes_tests`, `context_processors`, `csrf_tests`, `custom_columns`, `custom_managers`, `custom_methods`, `datatypes`, `datetimes`, `db_typecasts`, `decorators`, `defer`, `defer_regress`, `deprecation`, `dispatch`, `empty`, `empty_models`, `extra_regress`, `field_deconstruction`, `field_subclassing`, `file_storage`, `file_uploads`, `fixtures_model_package`, `flatpages_tests`, `force_insert_update`, `foreign_object`, `from_db_value`, `generic_inline_admin`, `generic_relations`, `generic_relations_regress`, `get_earliest_or_latest`, `get_object_or_404`, `handlers`, `httpwrappers`, `humanize_tests`, `inline_formsets`, `known_related_objects`, `logging_tests`, `m2m_and_m2o`, `m2m_intermediary`, `m2m_multiple`, `m2m_recursive`, `m2m_regress`, `m2m_signals`, `m2m_through`, `m2m_through_regress`, `m2o_recursive`, `managers_regress`, `many_to_one`, `many_to_one_null`, `max_lengths`, `middleware`, `middleware_exceptions`, `migrate_signals`, `migration_test_data_persistence`, `model_enums`, `model_formsets`, `model_formsets_regress`, `model_inheritance`, `model_package`, `model_utils`, `modeladmin`, `multiple_database`, `mutually_referential`, `nested_foreign_keys`, `no_models`, `null_fk`, `null_fk_ordering`, `null_queries`, `one_to_one`, `or_lookups`, `order_with_respect_to`, `ordering`, `pagination`, `project_template`, `properties`, `proxy_model_inheritance`, `proxy_models`, `queryset_pickle`, `raw_query`, `redirects_tests`, `requests_tests`, `reserved_names`, `resolve_url`, `responses`, `reverse_lookup`, `save_delete_hooks`, `select_related`, `select_related_onetoone`, `select_related_regress`, `settings_tests`, `shell`, `signals`, `signed_cookies_tests`, `signing`, `sitemaps_tests`, `sites_framework`, `sites_tests`, `sphinx`, `staticfiles_tests`, `str`, `string_lookup`, `swappable_models`, `syndication_tests`, `template_loader`, `test_client`, `test_client_regress`, `test_exceptions`, `unmanaged_models`, `update_only_fields`, `urlpatterns`, `urlpatterns_reverse`, `validation`, `version`, `wsgi` and `xor_lookups`, every inventoried method has a named case. This says nothing about untested behavior elsewhere.

The label on a native method is a reviewable assertion about its scope. The audit verifies the source mapping and execution. It cannot prove that a translation captures every implication of a Python test. A test of equivalent behavior through a Blood API does not imply compatibility with Python imports, subclassing, third-party packages, exceptions or on-disk formats.

Django on SQLite skips five `queries.test_qs_combinators` methods that order and slice compound branches, plus one `DecimalFieldTests` round trip at 30 decimal places. They remain partial here. The optional PostgreSQL job runs 123 original Django methods including those six. The native adapter exercises the original query scenarios and checks fixed-scale text values, comparisons and nullable results. The additional 62 Django aggregation methods have SQLite-only Blood adaptations. A PostgreSQL reference pass does not increase the SQLite-based count.

## What ran in Django

The [complete SQLite run](../compatibility/reports/django-runtime.csv) found **14,674 distinct methods with at least one passing Python execution**. Of these, 14,673 have passing named Blood adaptations and **1 still need a full port**. This subset provides reproducible starting cases. The other 2,128 entries include expected failures, skips, and definitions that did not have a matched execution. Their applicability remains open.

[Adding the PostgreSQL runs](../compatibility/README.md#compare-sqlite-and-postgresql-test-discovery) identifies **857 more passing definitions**, including 580 in `postgres_tests`. Across SQLite and PostgreSQL, 15,531 definitions passed at least once. **858** of these still need a full port. The other 1,271 unresolved definitions include 518 observed only as skips, seven expected failures without a pass, and 746 without a matched execution. All remain part of the 2,129 unresolved definitions. Changing backends does not establish whether an individual test applies to Blood.

The original scan found 16,660 definitions beginning with `test_`. The wider unittest prefix added 77 class methods, including names such as `test` and numbered GIS cases. A further 65 generated serializer tests map to the registration calls for JSON, JSONL, Python objects, XML and YAML. These changes increased the inventory by 142. They removed no prior entries.

The [area breakdown](../compatibility/reports/runtime-areas.csv) counts inherited methods once per source. Examples of passing Python cases awaiting a full port include 485 in migrations, 373 in authentication, 54 in forms and 85 in templates. To list exact labels and source links, run `python3 scripts/runtime_report.py --area migrations --missing`.

### Areas with native adaptations

These names match the upstream test directories. The [full CSV](../compatibility/reports/port-areas.csv) also includes areas with no adaptations. Partial tests count toward the remaining total.

| Django area | Named ports | Partial | Remaining | Source definitions |
| --- | ---: | ---: | ---: | ---: |
| `absolute_url_overrides` | 3 | 0 | 0 | 3 |
| `admin_autodiscover` | 1 | 0 | 0 | 1 |
| `admin_changelist` | 82 | 10 | 10 | 92 |
| `admin_checks` | 58 | 0 | 0 | 58 |
| `admin_custom_urls` | 7 | 0 | 0 | 7 |
| `admin_default_site` | 4 | 0 | 0 | 4 |
| `admin_docs` | 9 | 49 | 49 | 58 |
| `admin_filters` | 55 | 0 | 0 | 55 |
| `admin_inlines` | 73 | 15 | 15 | 88 |
| `admin_ordering` | 10 | 0 | 0 | 10 |
| `admin_registration` | 19 | 0 | 0 | 19 |
| `admin_scripts` | 218 | 0 | 0 | 218 |
| `admin_utils` | 47 | 5 | 5 | 52 |
| `admin_views` | 424 | 47 | 47 | 471 |
| `admin_widgets` | 77 | 17 | 17 | 94 |
| `aggregation` | 140 | 0 | 0 | 140 |
| `aggregation_regress` | 68 | 5 | 5 | 73 |
| `annotations` | 88 | 3 | 3 | 91 |
| `app_loading` | 7 | 0 | 0 | 7 |
| `apps` | 50 | 3 | 3 | 53 |
| `asgi` | 35 | 0 | 0 | 35 |
| `async` | 68 | 1 | 1 | 69 |
| `auth_tests` | 672 | 15 | 15 | 687 |
| `backends` | 191 | 124 | 124 | 315 |
| `bash_completion` | 7 | 0 | 0 | 7 |
| `basic` | 79 | 3 | 3 | 82 |
| `builtin_server` | 5 | 0 | 0 | 5 |
| `bulk_create` | 45 | 7 | 7 | 52 |
| `cache` | 181 | 19 | 19 | 200 |
| `check_framework` | 202 | 3 | 3 | 205 |
| `composite_pk` | 141 | 1 | 1 | 142 |
| `conditional_processing` | 24 | 0 | 0 | 24 |
| `constraints` | 99 | 4 | 4 | 103 |
| `contenttypes_tests` | 74 | 0 | 0 | 74 |
| `context_processors` | 3 | 0 | 0 | 3 |
| `csrf_tests` | 79 | 0 | 0 | 79 |
| `custom_columns` | 14 | 0 | 0 | 14 |
| `custom_lookups` | 30 | 4 | 4 | 34 |
| `custom_managers` | 35 | 0 | 0 | 35 |
| `custom_methods` | 1 | 0 | 0 | 1 |
| `custom_pk` | 14 | 1 | 1 | 15 |
| `datatypes` | 7 | 0 | 0 | 7 |
| `dates` | 6 | 1 | 1 | 7 |
| `datetimes` | 7 | 0 | 0 | 7 |
| `db_functions` | 299 | 18 | 18 | 317 |
| `db_typecasts` | 1 | 0 | 0 | 1 |
| `db_utils` | 5 | 1 | 1 | 6 |
| `dbshell` | 22 | 5 | 5 | 27 |
| `decorators` | 100 | 0 | 0 | 100 |
| `defer` | 36 | 0 | 0 | 36 |
| `defer_regress` | 18 | 0 | 0 | 18 |
| `delete` | 58 | 1 | 1 | 59 |
| `delete_regress` | 21 | 1 | 1 | 22 |
| `deprecation` | 11 | 0 | 0 | 11 |
| `dispatch` | 19 | 0 | 0 | 19 |
| `distinct_on_fields` | 0 | 7 | 7 | 7 |
| `empty` | 1 | 0 | 0 | 1 |
| `empty_models` | 2 | 0 | 0 | 2 |
| `expressions` | 206 | 3 | 3 | 209 |
| `expressions_case` | 88 | 1 | 1 | 89 |
| `expressions_window` | 71 | 4 | 4 | 75 |
| `extra_regress` | 12 | 0 | 0 | 12 |
| `field_deconstruction` | 38 | 0 | 0 | 38 |
| `field_defaults` | 15 | 2 | 2 | 17 |
| `field_subclassing` | 2 | 0 | 0 | 2 |
| `file_storage` | 111 | 0 | 0 | 111 |
| `file_uploads` | 40 | 0 | 0 | 40 |
| `files` | 37 | 8 | 8 | 45 |
| `filtered_relation` | 62 | 1 | 1 | 63 |
| `fixtures` | 47 | 1 | 1 | 48 |
| `fixtures_model_package` | 2 | 0 | 0 | 2 |
| `fixtures_regress` | 59 | 2 | 2 | 61 |
| `flatpages_tests` | 54 | 0 | 0 | 54 |
| `force_insert_update` | 13 | 0 | 0 | 13 |
| `foreign_object` | 68 | 0 | 0 | 68 |
| `forms_tests` | 793 | 29 | 29 | 822 |
| `from_db_value` | 6 | 0 | 0 | 6 |
| `generic_inline_admin` | 22 | 0 | 0 | 22 |
| `generic_relations` | 82 | 0 | 0 | 82 |
| `generic_relations_regress` | 27 | 0 | 0 | 27 |
| `generic_views` | 216 | 1 | 1 | 217 |
| `get_earliest_or_latest` | 9 | 0 | 0 | 9 |
| `get_object_or_404` | 4 | 0 | 0 | 4 |
| `get_or_create` | 47 | 2 | 2 | 49 |
| `gis_tests` | 0 | 643 | 643 | 643 |
| `handlers` | 38 | 0 | 0 | 38 |
| `httpwrappers` | 84 | 0 | 0 | 84 |
| `humanize_tests` | 15 | 0 | 0 | 15 |
| `i18n` | 151 | 88 | 88 | 239 |
| `indexes` | 13 | 18 | 18 | 31 |
| `inline_formsets` | 13 | 0 | 0 | 13 |
| `inspectdb` | 23 | 5 | 5 | 28 |
| `introspection` | 19 | 2 | 2 | 21 |
| `invalid_models_tests` | 291 | 16 | 16 | 307 |
| `known_related_objects` | 20 | 0 | 0 | 20 |
| `logging_tests` | 54 | 0 | 0 | 54 |
| `lookup` | 95 | 6 | 6 | 101 |
| `m2m_and_m2o` | 3 | 0 | 0 | 3 |
| `m2m_intermediary` | 1 | 0 | 0 | 1 |
| `m2m_multiple` | 1 | 0 | 0 | 1 |
| `m2m_recursive` | 12 | 0 | 0 | 12 |
| `m2m_regress` | 10 | 0 | 0 | 10 |
| `m2m_signals` | 14 | 0 | 0 | 14 |
| `m2m_through` | 55 | 0 | 0 | 55 |
| `m2m_through_regress` | 27 | 0 | 0 | 27 |
| `m2o_recursive` | 2 | 0 | 0 | 2 |
| `mail` | 103 | 34 | 34 | 137 |
| `managers_regress` | 14 | 0 | 0 | 14 |
| `many_to_many` | 38 | 1 | 1 | 39 |
| `many_to_one` | 43 | 0 | 0 | 43 |
| `many_to_one_null` | 14 | 0 | 0 | 14 |
| `max_lengths` | 3 | 0 | 0 | 3 |
| `messages_tests` | 61 | 1 | 1 | 62 |
| `middleware` | 106 | 0 | 0 | 106 |
| `middleware_exceptions` | 33 | 0 | 0 | 33 |
| `migrate_signals` | 3 | 0 | 0 | 3 |
| `migration_test_data_persistence` | 3 | 0 | 0 | 3 |
| `migrations` | 782 | 2 | 2 | 784 |
| `model_enums` | 22 | 0 | 0 | 22 |
| `model_fields` | 372 | 30 | 30 | 402 |
| `model_forms` | 184 | 1 | 1 | 185 |
| `model_formsets` | 81 | 0 | 0 | 81 |
| `model_formsets_regress` | 22 | 0 | 0 | 22 |
| `model_indexes` | 28 | 2 | 2 | 30 |
| `model_inheritance` | 57 | 0 | 0 | 57 |
| `model_inheritance_regress` | 30 | 1 | 1 | 31 |
| `model_meta` | 35 | 1 | 1 | 36 |
| `model_options` | 20 | 3 | 3 | 23 |
| `model_package` | 3 | 0 | 0 | 3 |
| `model_regress` | 21 | 1 | 1 | 22 |
| `model_utils` | 1 | 0 | 0 | 1 |
| `modeladmin` | 187 | 0 | 0 | 187 |
| `multiple_database` | 78 | 0 | 0 | 78 |
| `mutually_referential` | 1 | 0 | 0 | 1 |
| `nested_foreign_keys` | 7 | 0 | 0 | 7 |
| `no_models` | 1 | 0 | 0 | 1 |
| `null_fk` | 2 | 0 | 0 | 2 |
| `null_fk_ordering` | 1 | 0 | 0 | 1 |
| `null_queries` | 3 | 0 | 0 | 3 |
| `one_to_one` | 40 | 0 | 0 | 40 |
| `or_lookups` | 11 | 0 | 0 | 11 |
| `order_with_respect_to` | 10 | 0 | 0 | 10 |
| `ordering` | 34 | 0 | 0 | 34 |
| `pagination` | 23 | 0 | 0 | 23 |
| `postgres_tests` | 0 | 583 | 583 | 583 |
| `prefetch_related` | 120 | 1 | 1 | 121 |
| `project_template` | 1 | 0 | 0 | 1 |
| `properties` | 2 | 0 | 0 | 2 |
| `proxy_model_inheritance` | 3 | 0 | 0 | 3 |
| `proxy_models` | 30 | 0 | 0 | 30 |
| `queries` | 476 | 17 | 17 | 493 |
| `queryset_pickle` | 39 | 0 | 0 | 39 |
| `raw_query` | 30 | 0 | 0 | 30 |
| `redirects_tests` | 10 | 0 | 0 | 10 |
| `requests_tests` | 120 | 0 | 0 | 120 |
| `reserved_names` | 5 | 0 | 0 | 5 |
| `resolve_url` | 9 | 0 | 0 | 9 |
| `responses` | 55 | 0 | 0 | 55 |
| `reverse_lookup` | 3 | 0 | 0 | 3 |
| `save_delete_hooks` | 1 | 0 | 0 | 1 |
| `schema` | 175 | 45 | 45 | 220 |
| `select_for_update` | 3 | 35 | 35 | 38 |
| `select_related` | 20 | 0 | 0 | 20 |
| `select_related_onetoone` | 22 | 0 | 0 | 22 |
| `select_related_regress` | 9 | 0 | 0 | 9 |
| `serializers` | 120 | 15 | 15 | 135 |
| `servers` | 27 | 5 | 5 | 32 |
| `sessions_tests` | 121 | 5 | 5 | 126 |
| `settings_tests` | 57 | 0 | 0 | 57 |
| `shell` | 26 | 0 | 0 | 26 |
| `shortcuts` | 5 | 1 | 1 | 6 |
| `signals` | 22 | 0 | 0 | 22 |
| `signed_cookies_tests` | 12 | 0 | 0 | 12 |
| `signing` | 19 | 0 | 0 | 19 |
| `sitemaps_tests` | 51 | 0 | 0 | 51 |
| `sites_framework` | 5 | 0 | 0 | 5 |
| `sites_tests` | 27 | 0 | 0 | 27 |
| `sphinx` | 18 | 0 | 0 | 18 |
| `staticfiles_tests` | 133 | 0 | 0 | 133 |
| `str` | 2 | 0 | 0 | 2 |
| `string_lookup` | 4 | 0 | 0 | 4 |
| `swappable_models` | 2 | 0 | 0 | 2 |
| `syndication_tests` | 35 | 0 | 0 | 35 |
| `template_backends` | 21 | 10 | 10 | 31 |
| `template_loader` | 22 | 0 | 0 | 22 |
| `template_tests` | 1,425 | 16 | 16 | 1,441 |
| `test_client` | 118 | 0 | 0 | 118 |
| `test_client_regress` | 97 | 0 | 0 | 97 |
| `test_exceptions` | 5 | 0 | 0 | 5 |
| `test_runner` | 150 | 8 | 8 | 158 |
| `test_runner_apps` | 0 | 31 | 31 | 31 |
| `test_utils` | 191 | 18 | 18 | 209 |
| `timezones` | 58 | 28 | 28 | 86 |
| `transaction_hooks` | 20 | 1 | 1 | 21 |
| `transactions` | 38 | 2 | 2 | 40 |
| `unmanaged_models` | 3 | 0 | 0 | 3 |
| `update` | 25 | 5 | 5 | 30 |
| `update_only_fields` | 20 | 0 | 0 | 20 |
| `urlpatterns` | 40 | 0 | 0 | 40 |
| `urlpatterns_reverse` | 116 | 0 | 0 | 116 |
| `user_commands` | 48 | 4 | 4 | 52 |
| `utils_tests` | 583 | 14 | 14 | 597 |
| `validation` | 63 | 0 | 0 | 63 |
| `validators` | 14 | 1 | 1 | 15 |
| `version` | 5 | 0 | 0 | 5 |
| `view_tests` | 178 | 5 | 5 | 183 |
| `wsgi` | 6 | 0 | 0 | 6 |
| `xor_lookups` | 7 | 0 | 0 | 7 |

Of the 14,673 methods, 1,731 come from nine generators for templates, form fields, input formats, widgets, conditional requests, HTTP utilities, migration graphs, operation detection and optimization. The generator-specific [template audit](../compatibility/reports/template-audit.csv) identifies 31 further methods with unsupported fixtures or assertions and 182 outside the selected groups. The audit covers the generator alone. Handwritten tests also cover some of those methods. The [upstream manifest](../compatibility/reports/django-ports.json) identifies 343 source methods run via a concrete subclass. Running one backend does not verify every backend. Separate application comparisons, browser checks, property trials and a second run under AddressSanitizer do not increase the method count.

## Reproduce the review

Follow the [compatibility instructions](../compatibility/README.md#run-the-named-blood-ports) to rebuild the evidence. Run these commands from the project root to inspect the existing reports.

```sh
python3 scripts/port_report.py --check-doc
python3 scripts/port_report.py --area conditional_processing --require-complete
python3 scripts/port_report.py --area forms_tests
python3 scripts/port_report.py --require-complete
```

After verifying a new set of ports, run `python3 scripts/port_report.py --write-doc` to regenerate the area table from the same data as the CSV. Verification and packaging reject changed, missing or repeated rows.

The last command in the example intentionally exits unsuccessfully while any definition is unresolved. The report checker compares source fingerprints, inventory lengths and hashes, individual labels, file locations, statuses and summary counts. It cannot substitute for executing the native binaries. The release packaging script checks this consistency but allows incomplete development archives.

## Remaining work in priority order

1. **Database and migrations.** The migrations area has 2 unresolved definitions. The queries area has 17. Extend schema evolution, historical state, relation loading, inheritance, expression support, multi-database routing and backend-specific behavior. Test rollback, data preservation and failure modes on each supported database.
2. **Forms, templates and admin.** The forms area has 29 unresolved methods. The admin views area has 47. Extend model formset persistence to many-to-many relations and additional backends. Expand widgets, loaders, translation and timezone behavior, action handling, inlines and admin history retention. Reuse browser and database comparisons where output crosses several APIs.
3. **Authentication and web behavior.** The authentication area has 15 unresolved methods. Expand authentication backends, recovery for custom user models, session storage, streaming, async behavior, validators and authorization tests. Include failure cases and review security boundaries independently.
4. **Remaining packages and test applicability.** Review each unassigned source method, including the PostgreSQL, GIS, localization, utility and backend suites. For Python-specific mechanics, state which public invariant can be exercised in Blood. Preserve distinct records for genuinely inapplicable tests, unsupported features and incomplete ports. The current strict checker gives no automatic exemptions.
5. **Operational evidence.** Qualify the target platform, storage and failover arrangements with its operators. The [operating guide](operations.md) separates reproducible local checks from deployment-dependent work. Passing the test inventory alone cannot establish production readiness.
