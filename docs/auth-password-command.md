# Password-change command adapter

`PasswordChangeCommand` lets an authorized operator replace a password for a local SQLite account. It is a callable operation for a management host. It does not add a Polls CLI subcommand or expose a web endpoint.

The host must implement the `PasswordConsole` service. `system_username()` supplies the exact local account name or `.None` if unavailable. `read_secret(prompt)` must obtain one password entry without echo, history or logging. It returns `.None` on cancellation. The adapter has no default terminal reader. Use a protected input source. Keep credentials out of command arguments, process environment, shell history, debug traces and command results. The adapter makes no guarantee of memory zeroization.

## Running a change

Call the operation from an authorized management handler with `std.sys.Fs`, `PasswordEngine` and your console provider.

```blood
let command = PasswordChangeCommand {
    policy: AuthFormOptions { rules: account_password_rules(denylist_path)? },
}
let result = command.run(mut db,username)?
```

Omit `username` to use the exact system username reported by the host. A missing or malformed name fails before prompting. The adapter accepts only names allowed by the built-in username validator. It returns a `CommandResult` with code 0 on success or code 1 for a canceled or failed change. Storage and concurrent credential changes are typed failures. Output includes account names, so keep it in the authorized operator session.

The adapter prompts for a password and confirmation up to three times. Blank or canceled input aborts immediately. Mismatches do not run validators. The [form policy](auth-forms.md#password-limits) retains its default 12-character and 12-byte minimum. The adapter uses fixed diagnostics instead of copying arbitrary validator text into the output. The host remains responsible for ensuring that any application hooks or validators it installs also keep credentials private.

A password change owns its transaction, rechecks the credential observed before prompting, and revokes existing sessions. There is no password-validator bypass. Failed attempts leave the original credential and sessions intact.

## Selecting a database

Use `command.run_on(connections,username,alias)?` with the framework's `ConnectionHandler` for named databases. This path also needs `std.sys.Random` and `std.sys.Clock`. Configure a default database, SQLite engine name `django.db.backends.sqlite3`, and an existing regular database file under an application-owned directory. Symlink and hard-linked targets are rejected by the initial file check. Keep the directory trusted and stable while the file is opened. Do not construct connection settings from an untrusted request.

`suggested_username(mut db)?` offers a lowercase ASCII name for account provisioning. It removes spaces and Unicode combining marks and returns an empty suggestion for invalid or existing names. Pass `false` as the second argument to omit the duplicate check. `suggested_username_on(connections,alias)?` checks a named database. Password changes always use the exact supplied or system username, never the suggestion.

From `framework/`, run `blood test --frozen --engine native auth_password_command_tests.blood`. The tests use an isolated prompt provider and disposable databases.
