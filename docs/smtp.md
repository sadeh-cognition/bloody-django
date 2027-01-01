# SMTP on a local test relay

Use the [SMTP sources](../smtp) for development on Linux. They extend [EmailMessage](mail.md) in a separate build. A regular framework build does not open a mail connection. Both bundled providers restrict connections to IPv4 loopback, accept only `localhost` and `127.0.0.1` and skip DNS resolution. Use synthetic mail and disposable test accounts. The pinned Blood TLS implementation is pre-alpha and unaudited. This is unsuitable for production traffic or real credentials.

## Assemble or test the adapter

From `compatibility` in a clean checkout, use Blood 0.0.26 and the dependencies in the [build guide](../README.md). The TLS comparison also requires OpenSSL on the command path.

~~~sh
work=$(mktemp -d)
python3 smtp_ports.py --prepare "$work/native"
uv run --locked --with aiosmtpd==1.4.6 python smtp_ports.py --reports "$work/reports"
uv run --locked --with aiosmtpd==1.4.6 python smtp_comparison.py
~~~

`--prepare` creates a workspace with the unmodified production framework sources and the optional adapter and tests. The [manifest](../smtp/manifest/package.blood) exposes the locked `tls` and `tls.io` dependencies directly. The verification script checks the capabilities, source versions and hashes against the framework lock. Test sources cannot replace core files. A separate [verification run](../compatibility/smtp_ports.py) accepts `--archive` for a local copy of the exact Django source distribution.

## Send to a disposable relay

This example requires a plaintext test server listening at `127.0.0.1:1025`. The function containing it must propagate `SmtpError`.

~~~blood
provide { std.sys.Host,std.tasks.PoolTasks,SmtpLoopback } {
    let backend = SmtpBackend.new(SmtpSettings {
        host: "127.0.0.1",port: 1025,timeout: .Some(10),
    })?
    defer SmtpBackend.dispose(move backend)
    let message = EmailMessage {
        from_email: "Polls <polls@example.com>",
        to: ["reader@example.com"],
        subject: "Voting closes today",
        body: "Voting closes at noon.",
    }
    let count = backend.send_messages([message])?
    assert count == 1
}
~~~

`send_messages` returns a message count. A successful handoff to the local relay does not establish final delivery. To reuse a connection, call `open()?` before sending and `close()?` afterward. The result of `open` distinguishes a new connection, an existing connection and a suppressed failure. The backend closes a connection it opened for a single batch. Always arrange disposal at the ownership boundary. Use `close` explicitly to observe QUIT errors.

`SmtpOverrides` supplies per-instance settings. An empty credential overrides a nonempty configured value. Treat `settings()`, the envelope, command data and MIME content as private. Never log passwords, authentication frames or hidden recipients. Set a finite timeout in seconds. Invalid addresses and malformed headers still raise errors under `fail_silently`.

## Provider limits

* `SmtpLoopback` supports a local plaintext relay. It refuses to transmit credentials on an unverified connection. Its STARTTLS test checks rejection when the server does not advertise the extension.
* `SmtpImplicitLoopback` requires `use_ssl: true` and uses the system trust store, current time and configured host identity. It has no plaintext fallback. Client certificates and external relays are unsupported.
* Both providers use seven-bit MIME transport. Text requiring an eight-bit payload is encoded as quoted-printable. The adapter does not provide SMTPUTF8. Use the local outbox for the optional international recovery addresses.
* A trusted application can implement `SmtpWire`. It is responsible for certificate checks and truthful verified-connection state. The provider tests use synthetic responses and dummy credentials to exercise STARTTLS and AUTH PLAIN sequencing. They do not establish compatibility with a live submission service.

## Evidence

All 34 direct Django SMTP methods require successful original executions and a complete native suite in release and AddressSanitizer modes. The [SMTP report](../compatibility/reports/smtp-ports.json) identifies each method. The native suite includes eight additional regressions. An inherited case from a shared base class receives no extra credit.

The [delivery comparison](../compatibility/smtp_comparison.py) sends three messages from each client over a single connection, first in plaintext and then over implicit TLS 1.3. It checks the received SMTP envelopes, hidden recipients, line endings, dot handling, IDNA domains, decoded Unicode headers, multipart structure and binary attachment. The script creates a temporary local certificate authority and installs its public certificate only in the two test clients. It also checks that the ordinary system roots reject the test certificate. All test keys live in a temporary directory. The comparison adds no method credit.
