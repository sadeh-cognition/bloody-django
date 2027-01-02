# Redis cache overlay

Use Blood 0.0.26 on Ubuntu 24.04 x86-64. The optional module speaks RESP2 directly to local Redis servers over pathname Unix sockets. It does not listen for network traffic. It uses six Linux libc calls through the Blood extern service `RedisUnix`. The checks copy the framework into a temporary directory, grant those symbols to the copy and leave the original package untouched.

```blood
provide { std.sys.Host, RedisUnix } {
    let store = RedisCache.new(["/run/my-service/cache.sock"])?
    defer RedisCache.close(move store)
    store.prefix = "my-service"
    store.set("count", .Integer(41), .Seconds(60))?
    assert store.incr("count")? == 42
}
```

Pass a trusted socket inside an application-owned directory. Each linear cache owns at most one reusable session per server and closes every session on disposal. The first server receives writes. Additional entries supply randomly selected read replicas. Use `.PrimaryOnly` to direct reads to the primary. Replica synchronization is an administrator responsibility. An endpoint can be an absolute path or a `unix:///...` URL. Configuration includes a Redis database number, per-I/O timeout and one optional retry for reads after a receive timeout. Commands with ambiguous write status are never automatically repeated.

Cache integers are native Redis decimal strings. For nulls, booleans, UTF-8 strings and byte strings the serializer writes the same protocol 5 literals as Django's RedisSerializer on CPython 3.13. It reads a closed subset of protocol 4 and 5 literals and never executes pickle instructions. Collections, custom objects and unsupported opcodes fail validation. JSON uses a private tagged encoding. The adapter can read the original Briar tags, but older clients cannot read the new literals. Use separate namespaces for JSON, unsupported Python values or older clients. `RedisSerializer.dumps()` reports oversize input as `RedisError.Limit`. Encoded values are limited to 1 MiB. The adapter implements key versions, timeouts, set, add, get, delete, touch and increment. Existence testing and increment use separate commands as in Django 5.2.20, so concurrent expiry can race with the increment. This first adapter omits bulk commands, database flush, credentials and cluster management.

## Reproduce the tests

From the repository root, use `uv`, `apt-get`, `dpkg-deb`, a working Blood installation, framework prerequisites and the pinned Django 5.2.20 source. Use a fresh path for the output directory.

```sh
BLOOD_JOBS=1 python3 redis/replay.py --logs /tmp/briar-redis-report
```

The runner accepts `--django /path/to/django-5.2.20` and `--framework /path/to/framework`. It defaults to the pinned source under `~/.cache/briar/django-source/` and the adjacent framework directory. It verifies SHA-256 digests of four pinned Ubuntu packages and unpacks them without installing services. To reuse downloaded packages, provide `--debs DIRECTORY`. The private reference environment uses Python 3.13.11, redis-py 5.2.1, asgiref 3.14.0 and sqlparse 0.6.1.

Two disposable independent Redis 7.0.15 processes serve only private Unix sockets. The Django runner executes all eight Redis-specific methods. The native run also tests a primary and a separate read endpoint containing different values for the same key. This checks which server an increment actually contacts. Explicit Blood types check client and pool identities, and live PING, CLIENT ID and SELECT operations verify that the handles work. The runner checks each title in both release and ASan output, includes the supplementary regressions and rejects skips, cached verdicts, missing cases and refusals.
