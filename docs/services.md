# Application services

## Local cache

`LocalCache.new(256)?` creates a bounded in-process LRU over Blood's pinned cache package. It belongs to its owner. Retain the instance across requests to reuse cached entries. For concurrent access, the application must synchronize mutable access. Use application-owned keys, and include every dimension that can change the result, including user and language.

```blood
let c = briar.LocalCache.new(256, "example")?
c.set("title", "Coffee", .Some(60))
assert c.get("title") == .Some("Coffee")
assert !c.add("title", "Tea")
assert c.delete("title")
```

Provide `std.sys.Clock` for cache reads and writes. The default timeout is 300 seconds. A timeout of zero removes a value. `.None` disables expiration. A separate version number, defaulting to 1, creates a distinct key. The [cache tests](../framework/services_tests.blood) use a controllable clock. Distributed cache backends are separate future work.

## Email

For Unicode addresses, alternative bodies, attachments or an in-memory outbox, use the [MIME message API](mail.md).

`Email` has `sender`, `recipients`, `subject` and plain-text `body` fields. Its `send()?` method validates addresses, rejects control characters in headers and passes a MIME message to the selected `MailBackend`. Choose `FileMail(directory)` to capture a message locally or `ConsoleMail` for standard output. The optional `Sendmail` provider invokes the configured system mail transfer agent at `/usr/sbin/sendmail` and can deliver externally. No real messages were sent during verification. The local demo uses only `FileMail`.

## Background tasks

Include `task_model()` in the application schema. Use `enqueue(mut db, name, payload, delay_seconds)?` to append a job. Register a `TaskHandler` layer to interpret names and payloads. A worker calls `run_next_job(mut db)?` to claim and execute one ready job, returning false if no job can run. Outcomes are `.Done(result)`, `.Failed(reason)` or `.Retry(delay_seconds)`. [DemoWorker](../framework/main.blood) writes a queued message to a local outbox and retries temporary delivery failures.

```sh
cd framework
work="$(mktemp -d)"
./polls migrate "$work/app.db"
./polls queue-demo "$work/app.db"
./polls work "$work/app.db" "$work/outbox"
ls "$work/outbox"
```

The example command runs at most 100 jobs and exits. A lease defaults to 60 seconds. A later worker may retry an unfinished job after the lease expires. Completion checks the attempt number to prevent an old worker overwriting a newer result. Side effects can occur more than once, so handlers should be idempotent. Running a worker continuously, configuring retention, and supervising a distributed queue require additional operations work.
