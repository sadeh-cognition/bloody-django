# Optional password recovery

Recovery uses Briar's SQLite account models, [account forms](auth-forms.md), [MIME mail](mail.md) and libsodium-backed Signer. Applications opt in to routes and supply their own delivery service. Polls does neither.

## Configure and enroll

1. Add `recovery_model()` to an application migration after `auth_models()`. Its one-to-one contact table stores a verified address and a random revision per account. Multiple accounts may share an address.
2. After independent identity and mailbox verification, call `set_verified_recovery_email(mut db,user_id,email)?` with the numeric ID. Never let a public reset request enroll or replace this address. Replacement rotates the revision even for the same address. Use `remove_recovery_email(mut db,user_id)?` to unenroll.
3. Construct `PasswordResetTokens.new(key,3600)?` from at least 32 cryptographically random bytes kept in a secret store. The timeout is in seconds and defaults to Django's 259200 seconds. Include retiring keys as a third argument only for the rotation window. All issuance uses the current key. Provide `PasswordEngine` and `SignatureProvider`.
4. Configure `RecoveryMail { domain: "accounts.example.org", sender: "support@example.org", html: true }` from trusted settings. The domain must be a DNS name in ASCII, without a scheme, port or path. The sender and contacts use the mail transport's supported mailbox syntax. Contacts can use Unicode domains. The default enrollment and outbound transport require ASCII local parts. The default subject interpolates `{domain}`. A trusted `compose` callback may replace the whole message and controls recipients, so audit it for accidental forwarding.

## International contacts in the local outbox

An application with a separately verified mailbox can use `set_verified_international_email` and `PasswordResetForm.international()` to opt in to Unicode letters and numbers in the local part. The form looks up the verified address with SQLite's ASCII-only case comparison. It preserves non-ASCII characters, so `mike` and `mıke` select different addresses. The 64-byte local-part limit still applies. Replacing the verified address invalidates earlier links.

`PasswordResetForm.save` uses `MailOutbox.send_international` in this mode. This is a local delivery record for bare addresses. The standard sender still rejects international local parts. For delivery outside the application, use `messages` with an independently configured transport that supports the intended mailbox and header syntax. The built-in web reset view continues to use the default form.

## Request and delivery

Bind `PasswordResetForm.new()` with `form.bind(data)`. Its single field is `email`. Use `form.widget()`, `form.errors()` and `form.is_valid()` for presentation. Syntactically valid input succeeds regardless of account existence.

Queue requests for a trusted worker, rate-limit submissions, and return a uniform browser response. This package does not provide a queue or timing equalization. In the worker call `form.send(mut db,tokens,config)?` with your `EnvelopeMail` implementation. Use `form.save(mut db,tokens,config,mut box)?` with a `MailOutbox` for tests. The form looks up at most 100 active accounts per mailbox, matches addresses with ASCII case-insensitive comparison and sends to the stored verified address. It skips disabled passwords. Delivery errors propagate to the worker. Never expose a delivery count, failure, outbox, token, password or signed URL in responses or logs.

## HTTPS views

For a standalone recovery site, migrate `session_model()` alongside the account and contact tables. Supply `PasswordEngine`, `SignatureProvider`, and an application implementation of the shareable `RecoveryApplication` service. Its `settings()` operation creates a fresh `PasswordResetViews` per request. Its `enqueue(address)` operation persists every syntactically valid request to a private queue. Provide `PasswordResetSite(move database_path,move tokens)` under the HTTPS Gateway. The worker binds the address to a fresh form and uses the trusted mail settings above. Queue failure returns HTTP 503. Real deployments need a persistent queue, rate limits, delivery monitoring and access-log redaction.

`password_reset_routes()` returns the four routes. A site with mandatory authentication can use `password_reset_public_rules()` to exempt them from its login requirement. CSRF protection must remain enabled. The site rejects insecure requests.

| URL | Behavior |
| --- | --- |
| `/password_reset/` | Display the email form, then accept the CSRF-checked submission and redirect every valid address to the same confirmation page. |
| `/password_reset/done/` | Confirm submission without disclosing eligibility. |
| `/reset/<uid>/<token>/` | Check the emailed proof, save it in a fresh server-side session and redirect to the password form. The cookie is Secure, HttpOnly, valid for 15 minutes and scoped to `/reset/`. |
| `/reset/<uid>/set-password/` | Validate the session and proof. On POST, recheck both under the writer lock, persist the password, revoke outstanding sessions, consume the proof and rotate CSRF. |
| `/reset/done/` | Confirm the change without logging in by default. |

Configure `requested` and `completed` with local paths or resolvable route names. A custom `marker` replaces `set-password`. For optional post-reset login, migrate `backend_session_model()` and configure `ResetLogin` with an authentication chain and an explicit backend when needed. A failed login rolls back the password change and proof consumption.

For an existing application, call `views.dispatch(req,mut db,tokens,routes)?` only after Gateway checks. Return only `result.response` to the browser. The lower-level dispatcher constructs `result.messages` on the calling thread, so use a separate worker for email requests where lookup timing could disclose accounts. Keep the entire message list private. The [generated application test](../scripts/consumer_tests.blood) exercises the standalone site with an in-process HTTPS client. Its queue and keys are fixtures.

## Confirmation without the views

Generated HTTPS links point to `/reset/<uid>/<token>/` on your configured site. Treat the URL as a bearer credential. Strip it from access logs, set no-store and no-referrer, avoid third-party resources and redirect to a clean URL after retaining the credential in a protected server-side session. A GET can call `tokens.check(mut db,uid,token)?` for display only. Do not consume a link on GET.

On a CSRF-checked POST, pass the decimal UID as text, the original token and submitted `new_password1` and `new_password2` fields to `tokens.confirm(mut db,uid,token,data,options)?`. Configure `AuthFormOptions` with your account password policy. The outcome is one of the following.

* `.Rejected` covers missing, expired, future, stale, malformed or already-used links.
* `.Invalid(form)` exposes password validation errors for redisplay. The link remains usable.
* `.Changed(user,hooks)` confirms a committed password update, session revocation and execution of password-change hooks. Require a new login.

The final signature and eligibility check and the password update occur in one immediate writer transaction. The token binds the current password hash, user ID, contact, revision and timestamp. Only the timestamp and signature travel in the token. Password changes invalidate earlier links. When the optional table exists, `start_session` and `set_user_active(mut db,user_id,false)` invalidate links inside their writer transactions. A failed operation or outer rollback preserves the old revision. Reactivating a disabled account cannot resurrect its links. Existing applications without recovery need no schema migration. Custom service providers for `set_user_active` and `manage_accounts` must now include `std.sys.Random`, already provided by `std.sys.Host`.

Password verification alone does not count as a login. If a custom login flow bypasses `start_session`, explicitly call `revoke_recovery_links(mut db,user_id)?` as part of its transaction. Use `set_user_active` for account state changes. Direct SQL updates bypass these hooks. The token format is specific to Briar.

## Tests

From `framework/`, run `blood test --frozen --engine native auth_recovery_tests.blood auth_recovery_mail_tests.blood auth_recovery_lifecycle_tests.blood auth_recovery_views_tests.blood`. The interleaving test prepares two validated forms before committing either one, then exercises both final writer checks. It is deterministic and does not benchmark simultaneous processes. The two MIME tests use HTTPS and are labeled related because Django's fixtures expect HTTP.
