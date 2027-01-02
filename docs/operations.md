# Local operations and release gates

The executable targets Linux x86-64 on Ubuntu 24.04 with `libsodium.so.23` and `libcrypto.so.3`. HTTP servers bind to loopback. Keep them local and use synthetic credentials and data. Deployment to an external service is outside this release.

Review the [runtime and archive limits](python-boundaries.md) and [fixture requirements](fixture-formats.md) before importing data.

The [browser and service test runners](optional-ports.md#local-service-comparisons) use isolated processes. Their MariaDB, Memcached and Redis credentials, test settings, data and disposable sockets belong only to the fixture. The Polls readiness endpoint and load measurements cover the SQLite application. Verify other databases and caches separately.

## Build and verification

1. Install the pinned [Blood 0.0.26 release](https://github.com/anomalyco/blood/releases/tag/v0.0.26), Clang 18, its sanitizer runtime and Ubuntu's `libsodium23`, `libssl3t64`, `tzdata`, `xz-utils` and `bzip2` packages. Use Python 3.12 and uv for the compatibility checks.
2. Run `bash scripts/verify.sh` in Linux or WSL. This checks types and lint, tests release and native AddressSanitizer builds, compiles the Polls executable, builds a separate generated workspace and runs the compatibility suite. The [optional checks](../compatibility/README.md) require Chromium and local Docker images.
3. Use `--postgres` for the database and [GIS](gis.md) checks, including the [PostGIS](postgis.md) container. On Ubuntu 24.04 install `libgdal-dev`, `libgeos-dev`, `libspatialite-dev`, `libsqlite3-dev`, `libsqlite3-mod-spatialite` and `binutils`. Install `gettext` and run as a regular user for [translation command checks](gettext.md). For PostgreSQL, supply the local Docker images `postgres:16` and `postgres:17`. The test uses a new container with temporary storage, a random password and an ephemeral loopback port per run. It does not use a pre-existing application database.
4. For browser tests, run `cd compatibility && uv run --locked --extra browser playwright install --only-shell chromium` first. The command `bash scripts/verify.sh --browser --postgres --gettext --edge --load` runs the combined verification from the project root.

Pass both `--postgres` and `--gettext` to rebuild and check the combined method reports. With either flag alone the shared [optional checks](optional-ports.md) still run, including browser, cache and mail comparisons. A partial run leaves any existing combined reports unchanged.

The [optional adapter runs](optional-ports.md) in combined verification also need Ubuntu's `libargon2-1` and `libcrypt1` packages. They run in separate workspaces, including a two-way password interchange check on synthetic accounts.

For a broader native check, run `bash scripts/verify.sh --all-sanitizers`. This adds full UndefinedBehaviorSanitizer and ThreadSanitizer builds to the optimized and AddressSanitizer runs. All four must execute identical named test sets, including the framework's own tests. The command checks instrumentation, scope, individual outcomes and source stability before writing the counts to `compatibility/reports/native.json`. A later run without this flag replaces the summary with the two results it actually verified. The optional builds require Clang's sanitizer runtimes and a host that supports ThreadSanitizer. These checks cover only paths exercised by the tests.

The project's lint configuration allows `unwired_export` because the framework includes public library APIs that the Polls executable never calls. Other lint checks are enabled. The [workflow](../.github/workflows/verify.yml) includes the release archive and SHA-256 digest used for a fresh Linux runner. [The first hosted run](https://github.com/sadeh-cognition/bloody-django/actions/runs/52986375352) verified release and sanitizer tests, sample applications, PostgreSQL, Chromium, HTTPS and the loopback workload. The workflow now also checks the Linux archive in an isolated directory and uploads the archive and checksum as CI artifacts.

## Local HTTPS verification

Install OpenSSL and Nginx or set `NGINX` to an existing Nginx executable. Run `python3 scripts/check_deployment.py` from the project root after building Polls. The script creates temporary credentials, an IP certificate and a fresh database. It renders [the Nginx configuration](../deploy/nginx.conf.in) on free loopback ports and starts private child processes. It verifies the certificate, HTTPS redirect, host checks, security headers, CSRF, account password policy, secure cookies, rate limits and preservation of two committed votes and a login after killing and restarting the backend. No global Nginx configuration or service is changed. It does not simulate failure during a commit.

Polls uses plain HTTP on loopback by default. In the integration profile, `BRIAR_HTTPS_HOST` must equal the canonical lower-case host, including a nondefault port. Set it only behind an HTTPS-only proxy in an isolated environment. The backend treats every accepted connection in that mode as secure and ignores forwarded scheme headers. Any process able to reach the upstream port directly can bypass those proxy controls. Restrict access to the proxy alone before relying on them. The example uses explicit [proxy headers](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_set_header) and [request limits](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html).

```sh
cd framework
./polls check --deploy
BRIAR_HTTPS_HOST=127.0.0.1:9443 BRIAR_HSTS_SECONDS=3600 ./polls check --deploy
```

Exit status 1 reports policy findings. Status 2 indicates invalid configuration. Status 0 means these particular checks had no findings. The local HTTP profile reports W004, W008, W012 and W016. The sample HTTPS profile reports W005 and W021. Review subdomain control and HSTS preload implications before changing them. The command cannot establish that a proxy or certificate is correctly deployed. Consult [Django's deployment checklist](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/) for the broader review.

The [systemd unit](../deploy/briar.service) is an uninstalled example. It expects a binary under `/opt/briar/framework`, a protected `/etc/briar/upstream.env`, an already migrated database in the service state directory and a proxy pointing to loopback port 9180. Verify dynamic-user ownership and the support for sandboxing and network restrictions on the target system. `systemd-analyze verify` accepted the example with the executable path redirected to the local build. The system-wide service and its sandbox still need testing on the target host.

On a Linux machine with a running user systemd manager, `python3 scripts/check_supervision.py` starts a temporary [user service](https://man7.org/linux/man-pages/man1/systemd-run.1.html) with a disposable database. It records a vote, terminates just that service's main process, waits for [automatic restart](https://man7.org/linux/man-pages/man5/systemd.service.5.html) on the same port, verifies readiness and both votes, and stops the temporary unit. No system unit is installed. This optional drill uses the example's restart policy and delay, a two-start limit and a 90-second lifetime for each invocation.

## Polls health checks

Use GET or HEAD with the configured host over the same protected route as application traffic. Both probes return an empty response with `Cache-Control: no-store`. Keep access internal to your monitoring network. Use a modest interval because each readiness check opens a database connection.

- `/health/live/` returns 200 when the server routes requests. It does not open the database.
- `/health/ready/` returns 200 for a readable Polls database with a supported migration history. It opens the file read-only, compares the recorded snapshots, and checks [live column, key and index metadata](database.md#inspecting-a-live-sqlite-schema) for every declared model. A missing file, unavailable database or incompatible schema returns 503. It never creates or migrates the database.

`database_ready(path, history, minimum)` takes the lowest version supported by the running application. Polls supports both published versions. A successful response cannot establish write access, free disk space, physical index integrity or sustained capacity. The [proxy test](../scripts/check_deployment.py) covers GET, HEAD, method rejection, an absent volume, a wrong schema, a missing or extra column, changed type, default or nullability, a missing foreign key and recovery after restoring a private fixture.

Run `python3 scripts/polls_health.py 8000` on the application host, substituting the loopback port of the Polls server. A single sample prints one JSON record and exits with status 0 for `ready` and 1 for a failed probe. With `--watch --interval 10 --timeout 3` it samples repeatedly, pausing ten seconds between observations with a three-second timeout per socket operation. It emits the initial state, alerts on changes into `not_ready`, `unreachable` or `unexpected_response`, and reports recovery. Check the timestamps and the monitor process separately. Silence can mean either a stable state or a stopped monitor.

`python3 scripts/check_health_events.py` exercises both process profiles on temporary databases. It checks state transitions and vote persistence across a missing database, restoration, process shutdown and restart. The monitor writes to stdout. External alert routing, notification delivery, public proxy reachability and response by an operator still need verification on the deployment target.

## Mixed workload

`python3 scripts/check_load.py --seconds 120 --clients 6` creates a disposable database and uses four workers. It alternates page reads, static assets, form requests, valid votes and expected CSRF denials. It checks every response and compares the committed vote count and database integrity after shutdown, then restarts the server. [Recorded results](../compatibility/reports/load.json) include the executable digest. The verification script accepts `BRIAR_LOAD_DURATION` in seconds from 5 through 1800.

On Linux the driver samples the server process through `/proc` at startup, about once per second and after the last request. The report includes resident memory, the kernel memory high-water mark, open file descriptors and thread counts. These measurements exclude the load driver. A bounded run cannot establish the absence of a slow leak. The package checks the measurements, operation totals and persisted votes.

The workload reports median, 95th and 99th percentile latency for each operation and the full run. Each write must appear exactly once after restart.

## Two writers on one SQLite file

Run [the concurrent writer exercise](../scripts/check_concurrent_writers.py) with
`python3 scripts/check_concurrent_writers.py --report /tmp/writers.json`
and a fresh report path. Two four-worker servers share one disposable
database and the same advisory lock. Eight clients submit 352 votes.
Both servers must show the expected totals for each choice. After one
server stops, the other commits three more writes. The check stops the
second process, restores an offline snapshot and writes to the restored
copy. It verifies database integrity, foreign keys, the original rows
and the snapshot digest. Ten requests without a token must return 403.

This covers a single local filesystem and the threaded Polls handler.
It does not qualify separate hosts, network filesystems, uncoordinated
external writers or serial processes sharing a file.

## Restart with outstanding requests

Run `python3 scripts/check_recovery.py` against the compiled Polls executable. The test starts five disposable instances in turn, issues one acknowledged vote followed by four outstanding writes, and forcibly stops only its own child process at different delays. Each trial restarts on a new loopback port, checks readiness, records a new vote, and verifies the visible and stored counts, SQLite integrity and foreign keys.

A lost connection leaves the client uncertain whether a vote was committed. The test requires all acknowledged votes to persist and allows each interrupted request to account for zero or one extra vote in the total. It cannot identify an exact point within a storage transaction or prove exactly-once delivery. Do not retry a write blindly after a lost response. Power loss, network partitions and loss of storage require separate exercises.

## Rehearse a compatible binary rollback

Run [the rollback drill](../scripts/check_binary_rollback.py) from a checkout with the candidate Polls executable. Supply a trusted earlier Polls binary and its digest from the verified earlier package. The drill runs only on temporary loopback ports and new databases.

~~~sh
python3 scripts/check_binary_rollback.py "$PREVIOUS_POLLS" --previous-sha256 "$PREVIOUS_DIGEST" --report /tmp/rollback-results.json
~~~

Both the serial and four-worker profiles exercise the earlier binary, candidate, earlier binary and candidate in that order. The script confirms readiness and commits an HTTP vote at each stage. Between stages it stops the service, saves and verifies an offline snapshot, restores into a separate file and compares database contents. The return to the earlier binary uses the database **after** candidate writes. The check fails if a successful write disappears, a source file changes, the old executable cannot serve the upgraded schema or integrity checks fail.

This exercises a compatible Polls schema. A schema change that prevents the old binary reading current writes still needs its own tested data migration. Elapsed times include local snapshot and request checks and cannot establish a production recovery target.

## Data handling

The demo launcher uses a private data directory and a restrictive umask. Credentials are set via a transient environment variable for management commands. Do not put them in command arguments, code, shell history or generated reports. Keep uploads, outbox files and databases in directories controlled by the local account. Do not publish the upload directory under a static URL.

Stop all servers and workers before moving a database or changing a schema. Use the same binary and migration history when reopening it. Use the [offline snapshot tool](snapshots.md) on a closed, checkpointed SQLite database. The automated drill (`python3 scripts/check_snapshot.py`) restores a copy at a new path, compares all rows and runs the restored app to verify independent writes. Restore into a new location and compare the rows and integrity checks before switching. Reversal of an added column drops that column and its values. See [migration guidance](database.md).

The worker pool is opt-in. The sample uses an exclusive advisory lock around SQLite work in pooled mode. Do not mix multiple running servers or independent writers on the same demo file. The SQLite implementation is [Blood's bsqlite](https://github.com/anomalyco/blood/blob/v0.0.26/pkg/bsqlite/README.md). Every request opens a new connection. Profile lock contention and file system latency before increasing worker counts.

## Before handling real traffic

- [Blood's own warning](https://blood-lang.org/) identifies its cryptography and TLS as unaudited. No public TLS endpoint is configured. Password hashes use the system [libsodium password API](https://doc.libsodium.org/password_hashing/default_phf) via a narrow native interface. The surrounding code, hardening, cookie settings, proxy boundaries, CSRF, session lifecycle and other dependencies need independent review.
- A [runtime trap](https://github.com/anomalyco/blood/blob/v0.0.26/pkg/http/README.md#traps-and-recoverable-failures) can terminate the entire process. Extend failure and overload testing, isolate workers, rehearse supervision on the target system, and test recovery of user writes after loss of a process or disk.
- Test rate limiting, database contention, upload limits, storage quotas, observability and alerting. Review account recovery, audit logging, authorization, security updates, backups and restoration with the intended operator.
- Establish service objectives and run sustained workload and recovery tests on the chosen production backend. The [smoke benchmark](../compatibility/benchmark.py) measures a local native server and a Python WSGI server including the client. A short loopback run cannot establish capacity or production fitness.

The framework must be reassessed against these gates before making production claims.
