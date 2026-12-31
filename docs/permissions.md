# Accounts, groups and permissions

The [authentication module](../framework/auth.blood) uses SQLite, the existing libsodium password service and server-side sessions. The [group API](../framework/groups.blood) adds permission sets that multiple users can share.

See [authentication backends](backends.md) for a configurable login and permission chain.

## Set up accounts

Include `auth_models()` in the application's migration snapshots. It includes users, direct permissions, sessions, groups, memberships and group permissions. For an existing application that predates groups, keep all applied snapshots unchanged and add the models returned by `group_models()` in a new revision. See the [database guide](database.md).

Use `create_user(mut db, username, password, role)?` with `.Member`, `.Staff` or `.Superuser`. Only active staff can sign in to the built-in admin. A group can grant a model permission but cannot convert an ordinary member to staff. Active superusers receive every valid permission.

## Manage access from the command line

The local `polls` executable accepts a migrated SQLite database path followed by a username or group name. The following Bash example creates a staff account and gives it permission to view questions. It assumes the database already exists.

```bash
read -rs -p "Password for Fran " password
BRIAR_PASSWORD="$password" ./polls createstaff polls.db Fran
unset password
./polls creategroup polls.db Editors
./polls grantgroup polls.db Editors polls_question.view
./polls addtogroup polls.db Fran Editors
./polls groups polls.db Fran
```

The last command prints the JSON array `["Editors"]`. Supply passwords through `BRIAR_PASSWORD`. Positional password arguments are rejected.

| Commands | Arguments after the executable and command |
| --- | --- |
| `createuser`, `createstaff`, `createsuperuser`, `changepassword` | `DATABASE USERNAME` with `BRIAR_PASSWORD` set |
| `activate`, `deactivate`, `revokesessions`, `groups` | `DATABASE USERNAME` |
| `grant`, `revoke` | `DATABASE USERNAME PERMISSION` |
| `creategroup` | `DATABASE GROUP` |
| `addtogroup`, `removefromgroup` | `DATABASE USERNAME GROUP` |
| `grantgroup`, `revokegroup` | `DATABASE GROUP PERMISSION` |

## Assign permissions

Use a trusted management command or an already authorized administrator. The functions that modify accounts and assignments operate directly on the database. They do not authenticate the caller.

```blood
let editors = create_group(mut db, "Editors")?
let id = create_user(mut db, "Fran", password, .Staff)?
let _ = grant_group(mut db, editors, "polls_question.view")?
let _ = grant_group(mut db, editors, "polls_question.change")?
let _ = add_to_group(mut db, id, editors)?
let _ = grant_user(mut db, id, "polls_choice.view")?
```

The admin checks exact keys of the form `table.action`. Its actions are `view`, `add`, `change` and `delete`. Change permission also grants list and history access. Add or delete permission alone does not grant list or history access. Direct and inherited grants combine. A user who loses one grant retains access through any other matching grant. `User.can(mut db, permission)?` reads current account privileges on each call.

| Action | Function |
| --- | --- |
| List group names | `group_names(mut db, id)?` |
| End one membership | `remove_from_group(mut db, id, editors)?` |
| Revoke a group grant | `revoke_group(mut db, editors, "polls_question.change")?` |
| Revoke a direct grant | `revoke_user(mut db, id, "polls_choice.view")?` |

Membership and grant operations return true when they changed the database. Repeating the same operation returns false. Permission keys are case-sensitive and limited to 200 bytes. The framework does not assign per-object permissions or support explicit deny rules.

## Look up permissions

The [permission queries](../framework/auth_permissions.blood) read current grants from SQLite. Call `user.permissions(mut db)?` for sorted, deduplicated names, or pass `.Direct` or `.Groups` to select the source. Inactive and anonymous principals receive an empty list. Superusers can exercise any valid permission. Their list contains the names currently assigned in the database, since Briar has no separate permission catalog.

- `user.can_all(mut db, ["auth.test", "auth.edit"])?` checks every listed permission.
- `user.has_module_perms(mut db, "auth")?` checks for any permission in that application.
- `users_with_permission(mut db, "auth.test")?` returns active users with a matching direct or inherited grant, including active superusers. Pass `PermissionQuery { is_active: .None, include_superusers: false }` to search all accounts without automatically including superusers. An object-specific reverse lookup returns no matches.
- `PermissionCode.parse("auth.test")` validates the dotted format. Call `code.users(mut db)?` to search using a parsed code.

## Configure password checks

Polls runs [password validation](../framework/password_validation.blood) for CLI account creation, CLI password changes and the self-service password change form. New passwords need at least 12 Unicode characters, must fit in 12–4096 UTF-8 bytes and must pass the numeric and username similarity checks. Existing credentials continue to work. Calling `create_user` or `reset_password` directly enforces the byte limits. Applications calling those functions should first call `validate_password` with their own rules.

Set `BRIAR_PASSWORD_LIST` to an operator-controlled file for an additional common-password check. Configure the same value for both the server and the CLI. Polls checks the file at startup and reads it again when processing password changes. A bad file prevents startup. Without this setting, only the built-in checks run.

An application can load its own rules at startup. The following example returns a configuration error if the file cannot be used.

```blood
pub fn account_rules(path: str) -> Result<Vec<briar.PasswordRule>,str> needs { std.sys.Fs } {
    let .Ok(common) = briar.PasswordRule.common(path) else { return .Err("Cannot load password policy.") }
    let .Ok(similarity) = briar.PasswordRule.similarity() else { return .Err("Invalid similarity threshold.") }
    .Ok([move common, briar.PasswordRule.minimum(12), briar.PasswordRule.numeric(), move similarity])
}
```

Provide a regular, non-symlink file of UTF-8 lines, either plain or gzipped. Input and decompressed data each have an 8 MiB limit. For example, an operator with a verified Django source checkout can pass the path to `django/contrib/auth/common-passwords.txt.gz`. No denylist is bundled. Missing, unreadable, corrupt and empty resources return errors. `PasswordRule.common_text(entries)` accepts a list supplied in memory.

`validate_password(candidate, rules, [("username", name), ("email", email)])` returns all failures in order with their codes and messages. Supply only trusted profile fields. Similarity checks compare case-folded character counts against each configured attribute and its word components. `password_validators_help_texts` returns plain strings and `password_validators_help_text_html` returns escaped list markup as a string. `get_password_validators` recognizes the four built-in Django configuration names. It requires an explicit `password_list_path` for the common-password check.

Use `PasswordRule.custom` for an application check. To notify trusted hooks, call `password_changed(candidate, rules, profile, mut state)` only after a successful change. Never log the candidate or store it in the state record. Password verification and hashing remain with the existing libsodium service.

Run `blood test --frozen --engine native password_validation_tests.blood auth_permissions_tests.blood` from `framework/`. The standalone tests use a small local denylist fixture. Cases adapted from tests of Django's bundled data carry the `related` label.

## Disable an account or reset a password

Use `find_user(mut db, username)?` to look up an account, including an inactive one. It returns an optional `User` with a string `id` and no password hash. Convert the ID with `std.num.parse_i64` before passing it to the management APIs. For authentication, use `authenticate` or `session_user`.

- `set_user_active(mut db, id, false)?` disables the account and removes all its sessions. Setting the flag to true permits a fresh login. It cannot restore prior sessions.
- `reset_password(mut db, id, new_password)?` uses the existing Argon2id password service. It stores a new salted hash and removes all sessions for that user in one transaction. Supply 12 to 4096 bytes. No email or recovery token is sent.
- `revoke_sessions(mut db, id)?` signs out the user on every device without changing their credentials.

Each operation returns the number of sessions removed. The [tests](../framework/groups_tests.blood) cover role changes, idempotent membership, overlapping grants, account deactivation and revoking one user's sessions while preserving another's.

## Member accounts

Polls registers the [account views](../framework/accounts.blood) at `/accounts/`. An administrator can create a regular user with `createuser` and the same transient password mechanism used for `createstaff`. Visit [sign in](http://127.0.0.1:8000/accounts/login/) to use that account. The profile links to a change-password form and a POST-only sign-out button. Members have no staff access.

To include the same views in a new project, migrate `auth_models()`, call `account_patterns(mut routes)`, and dispatch route names starting with `accounts:` to `account_view(req, mut db)?`. Provide the system clock, random, filesystem and password services. All sign-ins use a fixed local destination. The password-change form checks the current credential and the repeated new password. Success revokes existing sessions and signs the current browser back in with fresh session and CSRF cookies. The [account tests](../framework/accounts_tests.blood) cover a second browser, the old credentials and failed submissions. The [HTTP account workflow](../scripts/check_accounts.py) starts temporary servers with and without worker threads, verifies denylist enforcement at the CLI and password form, tests account activation and revocation, and checks that old session cookies fail after changing a password. These views do not provide public signup or email recovery.
