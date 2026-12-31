# Optional password recovery

Recovery uses Briar's SQLite account models, [account forms](auth-forms.md), [MIME mail](mail.md) and libsodium-backed Signer. It installs no routes, enables no transport and leaves the Polls database unchanged.

## Configure and enroll

1. Add `recovery_model()` to an application migration after `auth_models()`. Its one-to-one contact table stores a verified address and a random revision per account. Multiple accounts may share an address.
2. After independent identity and mailbox verification, call `set_verified_recovery_email(mut db,user_id,email)?` with the numeric ID. Never let a public reset request enroll or replace this address. Replacement rotates the revision even for the same address. Use `remove_recovery_email(mut db,user_id)?` to unenroll.
3. Construct `PasswordResetTokens.new(key,3600)?` from at least 32 cryptographically random bytes kept in a secret store. The timeout is in seconds and defaults to Django's 259200 seconds. Include retiring keys as a third argument only for the rotation window. All issuance uses the current key. Provide `PasswordEngine` and `SignatureProvider`.
4. Configure `RecoveryMail { domain: "accounts.example.org", sender: "support@example.org", html: true }` from trusted settings. The domain must be a DNS name in ASCII, without a scheme, port or path. The sender and contacts use the mail transport's supported mailbox syntax. Unicode domains are supported for contacts, Unicode local parts are unsupported. The default subject interpolates `{domain}`. A trusted `compose` callback may replace the whole message and controls recipients, so audit it for accidental forwarding.

## Request and delivery

Bind `PasswordResetForm.new()` with `form.bind(data)`. Its single field is `email`. Use `form.widget()`, `form.errors()` and `form.is_valid()` for presentation. Syntactically valid input succeeds regardless of account existence.

Queue requests for a trusted worker, rate-limit submissions, and return a uniform browser response. This package does not provide a queue or timing equalization. In the worker call `form.send(mut db,tokens,config)?` with your `EnvelopeMail` implementation. Use `form.save(mut db,tokens,config,mut box)?` with a `MailOutbox` for tests. The form looks up at most 100 active accounts per mailbox, matches addresses with ASCII case-insensitive comparison and sends to the stored verified address. It skips disabled passwords. Delivery errors propagate to the worker. Never expose a delivery count, failure, outbox, token, password or signed URL in responses or logs.

## Confirmation

Generated HTTPS links point to `/reset/<uid>/<token>/` on your configured site. Treat the URL as a bearer credential. Strip it from access logs, set no-store and no-referrer, avoid third-party resources and redirect to a clean URL after retaining the credential in a protected server-side session. A GET can call `tokens.check(mut db,uid,token)?` for display only. Do not consume a link on GET.

On a CSRF-checked POST, pass the decimal UID as text, the original token and submitted `new_password1` and `new_password2` fields to `tokens.confirm(mut db,uid,token,data,options)?`. Configure `AuthFormOptions` with your account password policy. The outcome is one of the following.

* `.Rejected` covers missing, expired, future, stale, malformed or already-used links.
* `.Invalid(form)` exposes password validation errors for redisplay. The link remains usable.
* `.Changed(user,hooks)` confirms a committed password update, session revocation and execution of password-change hooks. Require a new login.

The final signature and eligibility check and the password update occur in one immediate writer transaction. The token binds the current password hash, user ID, contact, revision and timestamp. Only the timestamp and signature travel in the token. Password changes invalidate earlier links. When the optional table exists, `start_session` and `set_user_active(mut db,user_id,false)` invalidate links inside their writer transactions. A failed operation or outer rollback preserves the old revision. Reactivating a disabled account cannot resurrect its links. Existing applications without recovery need no schema migration. Custom service providers for `set_user_active` and `manage_accounts` must now include `std.sys.Random`, already provided by `std.sys.Host`.

Password verification alone does not count as a login. If a custom login flow bypasses `start_session`, explicitly call `revoke_recovery_links(mut db,user_id)?` as part of its transaction. Use `set_user_active` for account state changes. Direct SQL updates bypass these hooks. The token format is specific to Briar.

## Tests

From `framework/`, run `blood test --frozen --engine native auth_recovery_tests.blood auth_recovery_mail_tests.blood auth_recovery_lifecycle_tests.blood`. The interleaving test prepares two validated forms before committing either one, then exercises both final writer checks. It is deterministic and does not benchmark simultaneous processes. The two MIME tests use HTTPS and are labeled related because Django's fixtures expect HTTP.
