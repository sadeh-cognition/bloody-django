# Oracle comparisons

The [optional Blood package](../oracle/) supplies [OCI sessions and transactions](oracle-driver.md), [SQL compilation, introspection and schema operations](oracle-operations.md) and [Oracle Spatial queries](../oracle/spatial.blood). The comparison runner uses a dedicated package and a shared hashing helper from the framework. The Polls application continues to use SQLite. Existing applications do not gain a general Oracle ORM by running these tests.

## Run locally

Use Linux x86-64, Docker, the pinned Blood toolchain, uv, Clang with ASan and UBSan, a C compiler, binutils and the [GIS libraries](gis.md). Allow space for the [full XE image](https://github.com/gvenzl/oci-oracle-xe#image-flavors), the [full Free image](https://hub.docker.com/r/gvenzl/oracle-free/tags), client SDKs, two Python versions and temporary database storage. The two images occupied about 17 GB here before temporary files. Review each image's terms before use. Run from the repository root with a fresh private output directory.

```sh
uv run --project compatibility --locked --with oracledb==26.2.0 --with Pillow==13.0.0 \
  python -B compatibility/oracle_ports.py --reports /tmp/briar-oracle
```

Add `--archive /path/to/django.tar.gz` for the exact Django 5.2.20 archive identified in the lock file. Without this option the runner fetches the locked source. The [service helper](../oracle/service.py) starts two disposable, digest-pinned containers in succession. Only the local loopback interface receives a randomly assigned port. The runner generates credentials, uses distinct users for each profile and deletes each container when its run finishes. Do not point these tests at an existing service. Test creation requires administrative DDL in the disposable database. A forced interruption may require deleting the specific container left by that run.

The [runner](../compatibility/oracle_ports.py) requires all these stages.

1. Free 23.26.3 uses standard strings in FREEPDB1. A separate account imports the real Texas polygon, loads the spatial index and reads its large WKT value back. Any preflight failure aborts the run. The same server runs four GeoDjango methods and the entire five-test spatial workspace in both release and ASan. A network-isolated helper container extracts the pinned [OCI 21.3 client and SDK](../oracle/client.py) from the XE image. The helper runs tar without starting a second database.
2. XE 21.3 enables [extended strings](https://docs.oracle.com/en/database/oracle/oracle-database/21/refrn/MAX_STRING_SIZE.html) in XEPDB1 before creating test schemas. It runs the 40 other original methods and the threaded client stress test. It retains all 55 native tests in both modes, including the same five spatial tests. These operate directly on Oracle geometries and do not request the large polygon's WKT representation.
3. Before writing the report, the runner verifies every original identity and success, both native manifests, every per-mode verdict and the original source fingerprint. The five repeated native cases add no credit. Inspect `ordinary.csv`, `legacy.csv`, `spatial.csv` and both JSON verdicts in the report root and in `free/`.

**Client limitation.** A separate trial used the OCI 23.26.3 client against the Free server. Its first connection failed with ORA-28041 until the client extraction included Oracle's `lib/legacy.so`. All four Django cases and five release cases then passed. LeakSanitizer reported 37,233 leaked bytes in 88 allocations for each of the five native processes, including checks that opened a connection but issued no spatial query. The stacks did not establish the allocating library. Keep that configuration unverified. The comparison uses one OCI client version across both servers with leak detection enabled.

**XE limitation.** Four fresh attempts at the previous XE-only profile aborted on ORA-13199 during the preflight large-polygon read. An earlier XE comparison completed and a later diagnostic reached the union assertion. This intermittent server failure remains unresolved. The new comparison exercises the large-object round trip and every GeoDjango original on Free. The XE diagnostic below retains the original XE preflight, and distinguishes a preflight failure from a failed assertion.

| Original profile | Methods | Execution |
| --- | ---: | --- |
| Ordinary | 38 | XE 21.3, Python 3.12 and python-oracledb 26.2.0, including both collation checks |
| Legacy | 2 | XE 21.3, Python 3.10 and cx_Oracle 8.3.0 for the pooling restriction and hidden NO_DATA_FOUND exception |
| Spatial | 4 | Free 23.26.3, Python 3.10 and cx_Oracle 8.3.0 with GeoDjango and real spatial fixtures |

The legacy driver is for reference testing only. The modern driver encountered ORA-01461 while binding the large upstream polygon. The Blood tests call OCI directly. Python provisions the data, using the original fixture and GeoDjango's polygon orientation rules. Blood issues the spatial queries with bound values. The checks cover tolerance handling, unsupported distance expressions, invalid tolerance values and a positive indexed lookup. They do not establish support for all geometry types, coordinate systems or spatial lookups.

The [selection](../oracle/labels) identifies each original once. Both native suites run without verdict caching. The ASan run instruments the C bridge as well. A separate [four-thread test](../oracle/native/check_threads.c) checks overlapping checkouts, stale handle rejection and live borrows during pool shutdown with ASan and UBSan. No client libraries, database credentials or local log files ship in the repository. The [summary](../compatibility/reports/oracle-ports.json) contains the selected methods, both native manifests and the profile versions.

## Unresolved union tolerance

The [original aggregation test](https://github.com/django/django/blob/5.2.20/tests/gis_tests/geoapp/tests.py#L895) inserts Forney and expects a 32,000-metre tolerance to retain Houston and Forney, in that order. On XE 21.3 the Django assertion failed. The [native probe](../oracle/probes/union_tests.blood) observed Houston and Dallas. Both Dallas and Forney are inside Texas and close enough to merge. The probe also requires all three distinct points at default tolerance. The exact upstream expectation stays unchanged.

A diagnostic run on Oracle Free 23.9.0.25.07 (image `gvenzl/oracle-free@sha256:d0ccda114c18bf788cd4b2d29d83b04e29c6dca85a3385f558a90453989f4e6a`, FREEPDB1, standard strings) exercised the same five GIS methods with the Free service name. Django and both uncached native builds passed four and failed the same fifth. Blood measured a coordinate difference of 0.334389 against a limit of 0.00001. This earlier diagnostic profile is exploratory and awards no credit for the failed method.

```sh
uv run --project compatibility --locked --with oracledb==26.2.0 --with Pillow==13.0.0 \
  python -B scripts/check_oracle_union.py --reports /tmp/briar-xe-union
```

The [observer](../scripts/observe_oracle_union.py) records the return from the original GeoDjango `equals_exact` call. It observes the arguments in their original order and leaves the test and query untouched. The Blood probe records the actual vertices after checking the three-point control and rolling back the insert. It keeps both coordinate checks and also applies the [GEOS two-dimensional distance rule](https://github.com/libgeos/geos/blob/main/src/geom/Geometry.cpp) to each pair. A diagonal offset of 0.000008 along both axes fails this rule even though each coordinate by itself is within 0.00001. The probe checks the diagonal case and the inclusive boundary.

Fresh XE 21.3 and Free 23.26.3 runs supplied the following vertices to the Django assertion at line 908. Both uncached Blood modes on each server measured exactly the same ordered coordinates.

| Vertex | Required by Django | Observed by Django, Blood release and Blood ASan |
| --- | --- | --- |
| First | Houston (−95.363151, 29.763374) | Houston (−95.363151, 29.763374) |
| Second | Forney (−96.467222, 32.751389) | Dallas (−96.801611, 32.782057) |

On this XE installation, changing the [spatial vector acceleration](https://docs.oracle.com/en/database/oracle/oracle-database/26/spatl/spatial_vector_acceleration-system-parameter.html) session setting in a separate diagnostic left the coordinates unchanged. Standard and extended strings yielded the same vertices. The probe does not sort the inputs to the aggregate. It reads the vertices in Oracle's output sequence.

Use `--profile free` with a different unused directory for the [Oracle Free 23.26.3 full image](https://hub.docker.com/r/gvenzl/oracle-free/tags). The [service profiles](../oracle/service.py) pin the Linux amd64 digests, PDB names and server versions. Free uses standard strings and the same OCI 21.3 runtime as XE. This diagnostic is separate from the 44-method suite.

Read `union.json`, `reference.log`, `reference.json` and both native JSON verdicts. The observer recomputes the distance of each ordered vertex from the expected point. It checks the diagnostic against the first failing assertion in the Blood source. The report lists agreement with Django's observed vertices and compliance with its asserted tolerance separately. This diagnostic gives zero inventory credit. The probe runs both native modes after an assertion failure, exits unsuccessfully for any failed comparison and never changes the parity report. A server error before the assertion produces no completed comparison.

The [XE](../compatibility/audits/oracle-union/xe/union.json) and
[Free](../compatibility/audits/oracle-union/free/union.json) captures
recorded an ordered second-vertex distance of 0.33579239054063076
against a maximum of 0.00001 on both sides. The reference logs replace
machine-specific path prefixes with /checkout, /python and /reference.
Run `python3 scripts/check_dispositions.py` to recheck the native
observations, captured coordinates, Django assertion and summary together.
A changed outcome requires review of the open definition.

## Use the public driver in a generated project

The [scaffolding helper](../scripts/start_oracle_project.py) runs `polls startproject` and adds the Oracle drivers to the generated project's vendored Briar package. It builds the bridge with the supplied OCI SDK and links it in the package manifest. It keeps the standard Notebook example and the SQLite APIs. It gives the private CLI validation function a distinct name so the public `oracle_identifier` function remains available to OCI users. The destination must be new.

~~~sh
(cd framework && blood pkg fetch && blood build --frozen -o polls)
python3 scripts/start_oracle_project.py /tmp/new-oracle-project --sdk /path/to/instantclient/sdk
~~~

The project depends on a compatible Linux Oracle client at runtime. The generator does not distribute that client, install a system library or change the default database backend. The [example site](../examples/oracle/site.blood) uses the public `OracleConnection` methods directly. Handlers acquire a separate session per request and close it on every return. The shared service uses a threaded OCI environment and a synchronized handle registry. Keep each session under one request's ownership.

Run the [disposable HTTP comparison](../scripts/check_oracle_project.py) from a checkout with the built Polls executable, Docker and build prerequisites listed above. It provisions the SDK and client inside a temporary directory for this check.

~~~sh
uv run --project compatibility --locked --with oracledb==26.2.0 python -B scripts/check_oracle_project.py
~~~

Django creates the reference table from a model and uses the Django client with CSRF checks. Blood creates its own table, handles real loopback requests and restarts the server after a failed transaction. On XE 21.3, the serial and four-worker runs each matched all twelve statuses, including the missing token, empty title, length limit and duplicate-title cases. Seven accepted writes were present in each schema. Six were submitted concurrently to each Blood site. The comparison allows different commit order and checks the exact row multiset. The rendered response must follow the server's own primary-key order and preserve escaping.

This comparison covers explicitly bound SQL. The SQLite model, authentication and admin APIs still require SQLite. The test does not provide an Oracle implementation of those APIs or establish backend interchangeability.
