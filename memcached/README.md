# Memcached cache overlay

Use Blood 0.0.26 on Ubuntu 24.04 x86-64. The optional module implements Memcached text and binary commands over local Unix sockets. It shares the low-level Linux socket functions and libc grants from the adjacent Redis overlay. It does not need a Redis server, a Python client at runtime or any additional native package.

```blood
provide { std.sys.Host, RedisUnix } {
    let store = MemcachedCache.new(.Text("/run/my-service/cache.sock"))?
    defer MemcachedCache.dispose(move store)
    store.prefix = "example"
    store.set("count", .Integer(41), .Seconds(60))?
    assert store.incr("count")? == 42
    store.finish_request("example")?
}
```

Use a trusted socket inside an application-owned directory. A linear cache reuses one connection per selected endpoint. The default request-scoped lifetime disconnects on `finish_request`. Applications using the managed lifetime keep those connections until explicit disconnect or disposal. The request boundary dispatches a typed framework signal. Integrators must call it at the end of the request. Server names and host:port strings are accepted for configuration inspection. Only absolute socket paths and `unix:/...` locations can be opened. The no-delay option is retained in the client configuration. AF_UNIX has no TCP layer to configure.

The adapter supports get, set, add, delete, increment, decrement, touch, key versions and prefixes, and sequential multi-key helpers. Batches do not provide a transaction. Long expirations convert to Unix timestamps. An explicit server refusal to replace a value triggers deletion of the stale entry. Keep each server at its default 1 MiB item limit. The bounded transport can send up to 2 MiB to observe an oversized refusal and reads up to 1 MiB. Mapping across multiple sockets uses a local deterministic key hash and does not reproduce either Python client's distribution algorithm.

The serializer uses pymemcache flags for text, raw bytes and integers and supports exactly the four-byte protocol 4 and 5 encodings of null, true and false. Only those literal opcodes are accepted. There is no general unpickler. JSON uses a separate private flag. Use distinct prefixes for other clients unless their encoding, key mapping and flags agree.

## Reproduce the tests

From the repository root, use `uv`, `apt-get`, `dpkg-deb`, a working Blood installation, the framework prerequisites, the adjacent `redis/` overlay and the pinned Django 5.2.20 source. Use a fresh path for the output directory.

```sh
BLOOD_JOBS=1 python3 memcached/replay.py --logs /tmp/briar-memcached-report
```

The runner accepts `--django /path/to/django-5.2.20` and `--framework /path/to/framework`. It defaults to the pinned source under `~/.cache/briar/django-source/` and the adjacent framework directory. It verifies all SHA-256 digests before using Ubuntu packages unpacked under a private temporary directory. To reuse downloaded packages, provide `--debs DIRECTORY`. The reference environment uses Python 3.11.14, pymemcache 4.0.0, pylibmc 1.6.3, asgiref 3.14.0 and sqlparse 0.6.1.

The runner starts an unprivileged Memcached 1.6.24 instance on a private Unix socket, with TCP and UDP disabled. It executes 18 original methods covering 11 definitions. The seven base cases run against both Python clients and both native connection lifetimes. One additional native test covers both wire protocols. The Blood checks use a temporary copy of the framework and its lockfile. Release and ASan reports must contain every expected title without skips, cached verdicts, missing tests or refusals.
