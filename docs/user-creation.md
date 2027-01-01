# Creating privileged accounts

Use `UserCreationCommand` in a trusted, operator-only management process. This API grants administrative privileges. Keep the command, model descriptors, database aliases, process environment and password policy under operator control. The Polls executable retains its existing `BRIAR_PASSWORD` interface.

## Standard account

Install `auth_models()` and `auth_user_profile_model()` in your migrations. Supply a database opened with `open_database` and provide `std.sys.Fs`, `std.sys.Env` and `PasswordEngine` for a non-interactive call.

```blood
let command = UserCreationCommand {}
let options = UserCreationOptions { values: [
    ("username","ada"), ("email","ada@example.org"),
] }
let outcome = command.no_input(mut db,options)?
```

Read `outcome.code`, `stdout` and `stderr`. Propagate database and configuration failures separately. A successful account without an initial credential has an unusable password. Standard accounts go through `UserManager.create_superuser` and include an email profile. The profile does not verify address ownership or enable password recovery.

- Explicit field values take precedence. Missing login and required fields come from `DJANGO_SUPERUSER_` plus the uppercased field name. A supplied blank email is valid. Omission of the required option and its environment variable is an error.
- Only `no_input` reads `DJANGO_SUPERUSER_PASSWORD`. Protect the process environment and omit this variable when enrolling a credential separately. Never pass passwords on the command line.
- For `interactive` provide `ProvisioningConsole` and a non-echoing `PasswordConsole` in place of `std.sys.Env`. Return `.None` on interrupt or EOF to cancel. A non-terminal call skips creation. Each prompted field and the password pair allow at most 32 attempts.
- The manager enforces its required rules during persistence. The default retains the 12-byte minimum and numeric-password rejection. Optional `advisory_rules` allow an operator to acknowledge a warning interactively. Non-interactive calls reject those warnings. The Django test fixtures deliberately select shorter input limits to replay upstream data.
- Use `command.run_on(connections,words)` with the non-secret arguments after the command name for a file-backed SQLite alias. This adapter uses the existing management parser, accepts `--database`, `--noinput` or `--no-input`, `--verbosity` and declared field names, and requires capabilities for both input modes plus `std.sys.Clock` and `std.sys.Random`. It uses the application's existing settings. For an open connection, `parse(words)` also returns the selected alias, mode and typed options.

## Custom accounts

Set `command.custom` to a trusted `CreationModel`. `CreationModel.from_auth(registry.get_user_model()?, descriptors)` uses `AuthUserSchema` for login field, prompt order and unconditional single-column unique constraints. Supply a descriptor per declared field. Use `custom_backend: true` only with a backend designed for non-unique logins. A custom identity has a separate primary key space and requires its own compatible authentication backend.

- Migrate the account model and its constraints first. Fields support usernames, text, email, ISO dates, positive integer foreign keys and references to unique text columns. A text reference requires a SQL foreign key in the migration. See `user_creation_references_tests.blood` for a working schema.
- The conventional `password` column stores an Argon2id digest or an unusable marker. A model without that column skips password input. Recognized Boolean privilege fields are `is_admin`, `is_staff` and `is_superuser`.
- For `.Multiple` install the implicit `ManyToMany.new` join and indexes. Repeat the field option or enter a comma-separated list of IDs. A required relation with an explicit intermediary model is rejected. The principal and all joins share one atomic write. The command refuses an already active transaction.

The integration tests exercise real SQLite writes and constraint failures. Run `blood test --frozen --engine native user_creation_*.blood` from `framework`.
