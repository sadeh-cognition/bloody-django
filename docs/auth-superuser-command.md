# Superuser provisioning

`SuperuserCommand` creates an administrator using the [SQLite user manager](auth-user-manager.md). Install the user profile table first. This adapter is for an authorized local operator. Do not mount it on a request handler. The existing Polls CLI and its credential policy remain unchanged.

## Provisioning with login disabled

```blood
let command = SuperuserCommand {}
let options = SuperuserOptions {
    username: .Some("siteadmin"),
    email: .Some("siteadmin@example.org"),
}
let outcome = command.no_input(mut db,options)?
```

This mode has no credential source. It creates a superuser with an **unusable password**. A trusted operator can enroll a credential separately, for example through the [password command](auth-password-command.md). The profile email is not a verified recovery address.

Both options must be present. Pass `.Some("")` for an explicitly blank email. A missing email, an empty username, a duplicate normalized username or malformed input returns a failure result. Setting `verbosity: 0` suppresses the success message.

## Interactive provisioning

Provide the following application services to `command.interactive(mut db,options)?`.

* `ProvisioningConsole.is_terminal()` indicates whether a trusted terminal is available. If absent, the command emits a skip message and leaves the database unchanged.
* `ProvisioningConsole.read_field(prompt)` supplies non-secret username and email fields. The command uses the selected database when suggesting an available system username.
* [`PasswordConsole`](auth-password-command.md) supplies the system username and credential entries. The host must disable echo and avoid logs, history and traces. Never collect passwords through `read_field`.

A canceled prompt or exhausted retry limit returns code 1. The adapter allows up to 32 attempts per field. It checks matching, nonblank credentials and applies the configured `UserManager` password policy, including the default minimum of 12. Failed validation cannot be overridden. Callback diagnostic text is not copied into command output. Set `username_label` on the command for a localized username prompt.

For a named SQLite connection, use `command.no_input_on(connections,options,alias)?` or `command.interactive_on(connections,options,alias)?`. The [connection restrictions](auth-password-command.md#selecting-a-database) match those of the password command. The manager commits account and profile atomically. A competing insert or storage error propagates to the host. Do not treat skipped provisioning as a created account.

## Coverage

This adapter implements the built-in username and email fields. It does not interpret environment variables, import custom Python user models, accept a password as a command argument or install a CLI entry point. Its tests drive the same account manager as applications with isolated consoles, in-memory databases and disposable named database files. Run `blood test --frozen --engine native auth_superuser_command_tests.blood` from `framework/`.
