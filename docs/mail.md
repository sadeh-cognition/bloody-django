# Mail

Use `EmailMessage` to compose UTF-8 mail. The API separates the message seen by readers from the envelope used for delivery. It works with an explicit in-memory outbox or an application-supplied transport. The existing `Email` type and its plain-text `MailBackend` remain available to queued jobs.

See the [optional SMTP adapter](smtp.md) for a loopback relay and a comparison with Django.

## Compose and inspect

```blood
provide { std.sys.Host } {
    let email = EmailMessage {
        from_email: "Polls <polls@example.com>",
        subject: "Voting closes today",
        body: "Voting closes at noon.",
        to: ["reader@example.com"],
        bcc: ["archive@example.com"],
        reply_to: ["help@example.com"],
    }
    email.attach_alternative(.Some(.Text("<p>Voting closes at noon.</p>")),.Some("text/html"))?
    email.attach("hours.txt",.Some(.Text("Until 12:00 UTC")),"text/plain")?

    let box = MailOutbox {}
    assert box.send(email)? == 1
    let delivery = box.messages[0].clone()
    assert delivery.recipients == ["reader@example.com","archive@example.com"]
    assert delivery.mime.mimetype == "multipart/mixed"
    assert !delivery.mime.as_string().contains("archive@example.com")
}
```

The example requires a function that can propagate `EmailError` or a Blood test. The clock supplies the UTC date and secure randomness supplies message identifiers and MIME boundaries. HTML bodies are sent as supplied. Escape interpolated values in your template.

- `email.recipients()` returns the nonempty To, Cc and Bcc entries in order. Reply-To is excluded.
- `email.message()?` validates inputs and returns a `MimePart` tree with `headers`, `parts` and the transfer-encoded `payload`. Inspect the wire headers with `header(name)` and `get_all(name)`. The wire values can contain RFC 2047 encoded words.
- `email.prepare()?` additionally constructs a `MailDelivery` with mailbox-only envelope addresses and a snapshot of the original message. This object includes **private recipient data**. Transmit only `delivery.mime.as_string()` as the message body. Keep envelope addresses out of logs, previews and headers.
- `email.set_header(name, value)` sets one case-insensitive header override. A To, From or Cc override changes only the visible header. Additional address headers accept one mailbox per override. Use the typed lists for multiple addresses.
- `email.body_contains(text)` requires the text in the plain body and every text alternative. It ignores binary alternatives and attachments.

## Attachments

Pass `.Text` or `.Bytes` to `attach`. A missing type is inferred from common filename extensions. Unknown extensions use `application/octet-stream`. Valid UTF-8 bytes declared as text become text. Invalid UTF-8 text falls back to binary. Non-ASCII filenames use UTF-8 percent encoding. An `EmailAttachment` with `inline: true` and a mailbox-shaped `content_id` can be referenced by an HTML part. Use filenames without directory components.

For private stored files, call `email.attach_file(store, key)?` with a `FileStorage` and a relative key. This requires filesystem access and can also return `FileError`. Authorize the storage key before attaching it. The storage and mail size limits both apply.

`attach_message(child)?` composes a nested message. `attach_part(part)?` accepts a previously built MIME part. Raw `message/rfc822` attachments must be valid UTF-8 without overlong lines or NULs. Treat prebuilt parts and raw messages as trusted application input. The composer does not parse or redact their internal headers.

## Delivery and tests

`MailOutbox` retains up to 100 deliveries by default. Override `capacity` for smaller fixtures. `clear()` discards its snapshots. Each `send` returns the number of messages accepted, including zero for an empty recipient list. Multiple `MailConnection` values can send through the same outbox. A batch stops on the first failure and keeps earlier deliveries. A dummy connection only counts input messages and skips validation.

`MailSettings.notify(mut box, .Admins, subject, body)?` and the corresponding `.Managers` call use configured name/address pairs and skip empty lists. Configure `prefix` and `server_email` for your application.

An application can implement the `EnvelopeMail.submit` service and call `email.send()?`. The service receives the prepared envelope and message. A transport must use the envelope recipient list, including Bcc, and support the selected transfer encodings. The existing text-only Sendmail layer reads visible headers and cannot implement that contract. The core leaves network delivery to the application. The separate [SMTP build](smtp.md) can submit messages to a local IPv4 relay. It has no retry queue or outbound provider.

## Encoding and local sessions

Use the built-in EmailMessage for UTF-8 mail. Set a per-message encoding for Latin-1, ASCII, quoted-printable, or base64. Encoding applies to the message body, text alternatives and display headers. File attachments carry their own settings. The following code runs in a context with Clock and Random capabilities and propagates EmailError.

~~~blood
let email = EmailMessage.new("Notice",.Some("Résumé"),"office@example.org",["to@example.org"])
email.encoding = MailEncoding.for_message(.Latin1)
email.attach_alternative(.Some(.Text("<p>Résumé</p>")),.Some("text/html"))?
email.attachments.push(mime_text("Notes","plain",.Some(.Utf8))?)
let mime = email.message()?
let wire = mime.as_bytes(true)
~~~

The independent mime_text constructor follows standard MIME defaults, including base64 for explicit UTF-8. Framework text bodies use 7bit or 8bit as appropriate, switching to quoted-printable for overlong lines. These are value policies sharing a single encoder. No Python process or shared mutable charset registry is involved. MimePart.as_bytes() uses LF by default. Pass true for CRLF, or call as_string() for the existing CRLF string representation.

EscapedMailText.from_ascii(raw) represents non-ASCII bytes using surrogateescape code points outside Blood strings. Supply this in place of a normal body with EmailMessage.message_escaped(). The UTF-8 line-length check operates on recovered bytes. Undecodable short payloads use a reversible base64 transfer and long lines use quoted-printable. MimePart.decoded_payload() reads back the transfer-decoded bytes of a leaf.

MailConnection.session() owns a local outbox and optional open and close hooks. Its with_connection() accepts a MailOperation that composes messages while borrowing the open session. send_iter() pulls messages from a MailIterator and stops at the first error. Already delivered entries remain in the outbox. Closing is idempotent and nested sends leave an explicitly opened session active.

Use MailProviders.get_connection() for configurable local, file, console, custom, or application-supplied SMTP delivery. Its optional string options are scoped to a single backend instance. A transport storage error can be suppressed with fail_silently. Invalid messages continue to fail. OutgoingEmail.set_connection() changes which channel may send a draft, using an opaque token that never enters the MIME stream.

LazyEmailMessage resolves subject, sender, and recipient strings with the Translator passed at delivery. Explicit message IDs may be supplied in headers. For generated IDs the default domain is localhost. Supply a trusted hostname resolver to EmailMessage.with_fqdn() to use an IDNA-validated local hostname. Legacy Unicode and specially quoted local parts are supported for displaying headers. Delivery envelopes still require a transport-compatible address. This feature does not negotiate SMTPUTF8.

Message size limits are applied to source bytes before MIME transfer encoding. Charset choices are UTF-8, ISO-8859-1 and US-ASCII. Neither Python charset codecs nor Django's entire backend keyword surface are imported. Existing applications persisting hand-written EmailMessage or EmailAttachment JSON should account for the new encoding and message_domain fields when reading older snapshots.

## Limits

Composition allows at most 500 combined To, Cc, Bcc and Reply-To entries, 64 additional headers, 100 combined alternatives and attachments, and 10 MiB of raw content per message. Encoding and outbox snapshots require additional memory. Header controls, Bcc overrides, invalid MIME types, reserved transport headers and overlong header lines fail before outbox insertion.

Delivery envelope validation supports common ASCII mailbox names, local aliases, Unicode display names and IDNA domains. It excludes quoted local parts, SMTPUTF8 local parts and full RFC address-list syntax. The composer supports UTF-8, Latin-1, ASCII, UTC dates and a bounded set of file types. Long text lines use quoted-printable. Binary attachments use base64. This is a message composer and local test backend, with no claim of general inbound email parsing.

Run `blood test --frozen --engine native mail*_tests.blood services_tests.blood` from `framework`. The mail tests include named Django 5.2.20 ports and independent defensive checks. The upstream shared backend tests run through Django's in-memory backend.

## Wire format check

Run `python3 scripts/check_mail.py` from the repository root in Linux or WSL. It uses a private temporary directory and an independent Python MIME parser. The check verifies the blind recipient is present in the envelope and absent from the message bytes, then checks the decoded headers, text and HTML alternatives, binary attachment and nested email. It does not submit a message for delivery.

## International recovery addresses

`set_verified_international_email` records a verified contact. Verify ownership before calling it. `PasswordResetForm.international()` opts in to bare mailbox addresses with Unicode letters or numbers in the local part. The ordinary form keeps its stricter defaults. The opt-in path preserves the intended recipient in a [local outbox](../framework/mail_international.blood). It does not negotiate SMTPUTF8. Do not pass international addresses to an ASCII-only transport.
