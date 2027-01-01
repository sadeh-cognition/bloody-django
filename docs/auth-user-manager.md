# User management and username normalization

Use the optional `UserManager` for account provisioning by trusted application code. It stores a profile email in a separate table. Existing Polls installations and `auth_models()` keep their current schema. A profile email **does not authorize password recovery**. Enroll a verified address through the [recovery API](auth-recovery.md) after proving control of the mailbox.

## Installation

Include `auth_user_profile_model()` after the ordinary authentication models when creating a database. On an existing installation, add that table in a new migration. The manager does not backfill existing profiles.

```blood
let models = auth_models()
models.push(auth_user_profile_model())
db_migrate(mut db,[Migration { version: 1, models }],1)?
let manager = UserManager { rules: account_password_rules(denylist_path)? }
let person = manager.create_user(mut db,"cass",.Some("cass@example.com"),.Some(password))?
```

The example requires a fresh database and a trusted server-supplied password policy. Load password rules at startup. The manager checks passwords against the configured rules and the [byte minimum](auth-forms.md#password-limits), both defaulting to 12. It uses the framework's existing Argon2id password service.

* `create_user` accepts optional email, optional password and a staff flag. Omitting the password or passing `.None` disables password login. Supplying an empty string fails validation. The manager stores an empty string when the email is absent.
* `create_superuser` grants both staff and superuser status. Explicitly false staff or superuser flags fail before insertion. Authorize the operator first and keep these flags under server control.
* `managed_user(mut db,name)?` returns the normalized username, current roles and profile email for a managed account. The profile does not expose a credential. Use `ManagedUser.has_usable_password(mut db)?` or `ManagedUser.check_password(mut db,candidate)?` for credential checks. Login also requires active status. Use the normal login flow to start sessions.
* `manager.set_password(mut db,person,.None)?` disables local password login and revokes sessions. An explicit new password replaces the credential and also revokes sessions. This operation is for a trusted administrator. Use the [authenticated change view](auth-views.md) when members change their own passwords.

The manager owns each write transaction and rejects nested calls. It commits both account and profile or neither. Password changes recheck profile identity and the previously read credential inside the transaction. Password-change hooks run after commit. The profile is a separate address book entry and does not change the delivery destination of recovery links.

## Existing usernames

The manager normalizes usernames with Unicode 15.0.0 NFKC. This can cause two previously distinct spellings to become the same name. The manager uses the built-in username character rules and the normalized value must fit 150 bytes. Its database insert enforces exact uniqueness. Signup forms also reject ASCII case-insensitive duplicates.

For forms, `AuthFormOptions.normalize_usernames` defaults to false. Before enabling it, check every existing username for changes and collisions, resolve ambiguities explicitly, and migrate affected names. Enable the option consistently on signup and login. Avoid mixing a normalized manager with an unnormalized account creation path. Existing standalone `create_user` and `authenticate` helpers continue to use their supplied username as-is.

```blood
let options = AuthFormOptions { normalize_usernames: true }
let signup = AuthForm.create(options.clone())
let views = AuthViews { form_options: options }
```

`username_field_value(raw,maximum)` trims whitespace and returns overlong inputs unexpanded for the field validator. `normalize_nfkc(text)` handles compatibility expansion and canonical composition without trimming. Regenerate the Unicode tables with Python 3.12 using `python3.12 compatibility/unicode_norm.py`. Add `--check` to verify the generated files without writing them.

Run `blood test --frozen --engine native auth_username_tests.blood auth_user_manager_tests.blood` from `framework/`. These cases exercise synchronous APIs on SQLite. Async managers and custom model persistence remain separate work.

## Account tasks and host authentication

[AccountTasks](../framework/auth_manager_tasks.blood) uses one database
connection per task. Provide a file-backed `SessionDatabase` and the task
pool with host services. The manager runs with minimum length and numeric
password checks. Custom function-valued rules remain with the synchronous
manager. Each task joins before returning its result or typed error.

The [host authentication adapter](../framework/auth_provider.blood)
implements the three results expected by a mod_wsgi-style host.
An absent identity returns `.None`, a rejected one returns `.Some(false)`,
and an accepted identity returns `.Some(true)`. The host must keep that
distinction private and present a common failure message to clients.
The typed API works on a caller-supplied database connection. It does
not install an Apache module. Only the default user table supports group
lookup here. Custom providers must configure a unique text identifier
and password and activation fields.

`ManagedUser.has_usable_password` tests whether a credential was explicitly
disabled. A stored value in an unsupported format may pass that check but
still fail credential verification. Authenticate with the password checker.
For the optional last login accessor, install `login_tracking_model()`
in place of `user_model()` when creating the schema, or add its nullable
timestamp through a migration.
