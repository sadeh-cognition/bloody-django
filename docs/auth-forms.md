# Account forms

These forms work with Briar's SQLite `auth_models()`, native form widgets and libsodium password service. They don't install routes or change the existing account views. Construct one form per request. Supply users from trusted server-side identity checks, never from a submitted user ID alone.

| Constructor | Input fields | Prerequisite |
| --- | --- | --- |
| `AuthForm.login()` | `username`, `password` | Read `user()` only after a successful bind |
| `AuthForm.create()` | `username`, `password1`, `password2` | Your application permits public member signup |
| `AuthForm.change_password(user)` | `old_password`, `new_password1`, `new_password2` | Authenticated active user |
| `AuthForm.set_password(user)` | `new_password1`, `new_password2` | Trusted caller has independently authorized this reset |
| `AuthForm.admin_create(actor)` | Signup fields plus `usable_password` | Authenticated active superuser |
| `AuthForm.admin_password(mut db,actor,target)?` | `password1`, `password2` and, for an enabled password, `usable_password` | Authenticated active superuser |

Here is the body of a member signup handler after CSRF and request checks. It requires the `std.sys.Fs` and `PasswordEngine` services and propagates `bsqlite.Error` and `AuthFormError`. Supply the submitted name/value pairs as `data`. Load the configured password rules once at application startup.

```blood
let options = AuthFormOptions { rules: account_password_rules(denylist_path)? }
let signup = AuthForm.create(move options)
signup.bind(mut db,data)?
if signup.is_valid() {
    let member = signup.save(mut db)?
    // Use member.id for your own profile or application workflow.
} else {
    let controls = signup.render()
    // Put these controls inside your CSRF-protected POST form.
}
```

Every constructor accepts a trailing `AuthFormOptions`. Its default checks a minimum of 12 characters and rejects all-numeric passwords. `account_password_rules(path)` adds similarity and local common-password checks. Passing an empty path omits the denylist. A configured file that cannot be read fails startup. Input preserves password whitespace.

## Password limits

A new credential must pass both the configured validators and a byte-length check. The default `minimum_password_bytes` is 12. The maximum is always 4096 bytes. Binding a password form with a minimum outside 1–4096 fails with `AuthFormError.Invalid`. Existing credentials can still be checked at login and as the old password on a change.

Set both options explicitly when a compatibility test needs shorter inputs. For example, the Django view tests use this per-request configuration with short fixtures.

```blood
let options = AuthFormOptions {
    minimum_password_bytes: 8,
    rules: [PasswordRule.minimum(8), PasswordRule.numeric()],
}
let views = AuthViews { form_options: options }
```

Keep these settings under server control. Choosing a lower minimum weakens the default policy. Changing only the byte minimum leaves the default 12-character validator in place. Changing only the rules leaves the default 12-byte minimum in place. The same per-form policy applies during validation and persistence for creation, password change, password setup and admin forms. To keep an application's policy consistent, configure signup, change and recovery together. The standalone `create_user` and `reset_password` helpers and the Polls member site retain their 12-byte minimum.

## Lifecycle

* `bind(mut db,data)?` resets previous results, binds declared controls using the final submitted value for each name, and applies field checks, database checks and password rules. `errors(name)`, `has_error(name,code)` and `error_data()` expose validation problems. Use the empty name for form-wide errors. Authorization and database failures propagate separately.
* Login verifies a password and an active account. An optional `login_check` callback can further restrict who may sign in. `user()` returns the verified principal on success. Login doesn't write a session. Rotate the session identifier and CSRF token when signing in. Apply rate limits and uniform outward errors where disclosure of account state is a concern.
* `save(mut db,false)?` previews a member without writing or invoking password-change hooks. `save(mut db)?` owns its transaction, rechecks administrator eligibility, checks for a stale target password or newly taken username, then commits. Repeated commits, nested transactions and saving a login form are rejected. `hook_state()` contains results from successful post-commit password hooks.
* Both signup modes create ordinary members. Submitted roles are ignored. Only the administrator modes expose `usable_password=false`, which leaves the account without a usable local password. Changing, resetting or disabling a password revokes **all** existing sessions, including the caller's. Require a new login or perform a separately authorized session rotation.
* `render()` emits labels, controls, password help and errors. It omits passwords on redisplay. The application supplies the enclosing form, CSRF token, submit control, TLS and no-store response policy. Never log the submitted data, form or `cleaned()` password values. Discard forms once the request completes.
* `localize(catalog,language)` resolves labels, password help, duplicate-user and inactive-account messages before binding. `profile_fields` declares optional signup values for password similarity checks. Applications must validate and persist their profile data separately. Callbacks and field definitions are trusted application configuration.

## Compatibility and bounds

Briar uses SQLite's ASCII case-insensitive comparison for signup duplicate checks, exact username lookup for login and a 150-byte username storage limit. For opt-in Unicode 15.0.0 NFKC normalization, see [existing usernames](auth-user-manager.md#existing-usernames). These forms do not provide arbitrary user models or custom backend dispatch. Password setup alone confers no proof of reset authority. Never expose `set_password` directly to an unauthenticated route.

The native tests mirror selected Django 5.2.20 `auth_tests.test_forms` methods. The success cases use the short upstream inputs with explicit test policies. The signup test checks the user representation as well as the persisted identity. Additional native cases cover privilege revocation, signup races, stale password updates, session revocation and callback timing.

From `framework/` run `blood test --frozen --engine native auth_forms_tests.blood auth_login_tests.blood auth_password_forms_tests.blood`.
