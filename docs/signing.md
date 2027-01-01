# Signing values and cookies

Use [Signer](../framework/signing.blood) for integrity checks on UTF-8 data and [TimestampSigner](../framework/signing_objects.blood) for time-limited data. The implementation uses the [libsodium HMAC APIs](https://doc.libsodium.org/advanced/hmac-sha2) and the [Django 5.2 signing formats](https://docs.djangoproject.com/en/5.2/topics/signing/). Anyone holding the token can read it. An authenticated token can be replayed unless the application also checks server-side state.

Provide `briar.PasswordEngine` and `briar.SignatureProvider` at the trusted program or test root. Clock-based operations also require `std.sys.Clock`. The library delegates hashing, authentication and constant-time comparison to the system libsodium. Keep raw FFI operations inside trusted code.

## Purpose and key rotation

Use an unpredictable secret from a protected source for each environment. Use a distinct salt for each application purpose and format. Keep keys, derived keys, signed tokens and authorization headers out of logs. The caller manages the secret bytes. There is no implicit default key.

```blood
pub fn verify_invite(key: [u8], previous: [Vec<u8>], token: str) -> str
    needs { briar.PasswordEngine, briar.SignatureProvider, std.sys.Clock }
    fails { briar.SigningError } {
    let signer = briar.TimestampSigner.new(key,"example.invite.v1",":",previous)?
    signer.unsign(token,.Some(900))?
}
```

Sign with `signer.sign(value)?`. Only the first key signs. Verification tries that key and each supplied fallback. Remove retired keys after the longest outstanding token lifetime. A missing separator or invalid tag raises `BadSignature`. Expiry raises `Expired`. Age is measured in whole seconds. Run on hosts with synchronized clocks. The explicit `sign_at` and `unsign_at` functions take Unix seconds for deterministic tests.

The default HMAC algorithm is SHA-256. SHA-512 is available through the optional fifth constructor argument. Unsupported algorithms and ambiguous separators are rejected. The default salts for `Signer` and `TimestampSigner` follow their Django class names. For Django's module-level `dumps` and `loads`, explicitly select the salt `django.core.signing`.

## Typed data

Use `sign_object(value, compress)?` and `unsign_object<T>(token)?` on a Signer. Use `dumps(value, compress)?` and `loads<T>(token, max_age)?` on a TimestampSigner. Data must implement `std.Json`. Compression defaults to false. When enabled it uses zlib only when the encoded payload shrinks. Verification precedes decompression and JSON decoding. The JSON size limit is 1 MiB. JSON object order, numeric formatting and custom field encodings may differ across runtimes. [Interoperability tests](../framework/signing_tests.blood) include fixed Django SHA-256 and SHA-512 outputs, Unicode JSON, compressed data and expiry boundaries.

## Cookies and client-held sessions

[SignedCookie](../framework/signed_cookies.blood) uses the length-delimited cookie salt in Django 5.2.20. The legacy salt fallback stays disabled. Use `SignedCookie.new(key, "preferences", "ui.v1", options)?` with `SessionOptions`. `set(move response, value, .Some(3600))?` adds a cookie. `get(req, .Some(3600))?` checks its signature and age. Apply an explicit server-side age limit on reads. A browser's Max-Age attribute alone cannot enforce expiry. The value must consist of unquoted cookie characters and the full header must fit in 4,096 bytes. Set `secure: true` on HTTPS.

[CookieSessionStore](../framework/signed_sessions.blood) stores small, anonymous preferences in an authenticated, uncompressed cookie using Briar's typed session format. The default name is `briar_state`, with Secure, HttpOnly and SameSite=Lax. Construct a store with `CookieSessionStore.new(key)?`, call `store.open(req)?`, use the ordinary Session data methods, then call `store.finish(mut visit, move response)?`. The store rejects reserved names and database session IDs. It checks expiry, drops invalid data, preserves Vary and skips writes on server errors. To use [messages](messages.md), call `messages.update(mut visit)` before finishing.

Cookies from this store are independent of Django session encodings and [Briar's server-side store](sessions.md). Clearing a browser cookie does not revoke a previously copied cookie. Use database-backed sessions for authentication or data requiring immediate revocation. Keep credentials and sensitive data off the client. The signing API has not received an independent security audit.

## Checking key configuration

Call `briar.check_secret_key(.Some(primary))` and `briar.check_secret_key_fallbacks(.Some(fallbacks))` before constructing signers from text settings. The first returns a `security.W009` warning when the key is missing, has fewer than 50 characters or five distinct characters, or begins with `django-insecure-`. The second returns `security.W025` with the index of each affected fallback. It also distinguishes a missing collection from an empty list. Each warning exposes `id`, `setting` and `message()`. Diagnostics omit the supplied secrets.

These match Django's configuration checks. They don't measure randomness. The low-level signer accepts arbitrary nonempty byte keys, and these optional warnings don't change key selection or rotation.

## Django utility compatibility

The separate `DjangoCrypto` service uses the system OpenSSL 3 library. `pbkdf2` takes byte strings for the password and salt, an iteration count and optional output length and digest. Zero length selects the digest width. Output is bounded to 65,536 bytes. Use trusted configuration for the iteration count. `salted_hmac` takes a key salt, message, explicit secret and optional algorithm and returns raw bytes. These utilities support SHA-1 for existing Django formats, SHA-256, SHA-512 and BLAKE2b-512. They do not change the default signing or account password format.

`constant_time_compare_bytes` now accepts byte slices, including strings, and requires `PasswordEngine` for the system libsodium comparison. Existing direct callers must provide this service.
