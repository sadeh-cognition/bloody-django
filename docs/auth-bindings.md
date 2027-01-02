# Authentication and session bindings

This addition covers six Django 5.2.20 defining methods. The pinned SQLite replay executes fourteen methods, including all nine inherited session variants. See `direct.txt`, `results.csv` and `markers.tsv`. Source and tests credit the Django Software Foundation and contributors under `compatibility/LICENSE.Django`.

## Provisioning commands

`SuperuserRunner.new()` owns the actual standard input handle. `runner.bind(command)` selects the shared default handle. `command.with_stdin(stream)` binds an explicit handle. An invocation's `no_input` method retains but never consumes the input. `interactive` reads nonsecret values from this handle and delegates password prompts exclusively to `PasswordConsole`. A scripted source can report the exact missing prompt with a typed `ValueError`. Use `close(move ...)` on each owning input, invocation and runner. The existing ambient-console API delegates to the same provisioning and validation code.

## Profile tokens

`PasswordResetTokens.issue_for_profile` and `check_for_profile` use trusted `AuthUserSchema` metadata. They read either the ordinary account's stored profile or a custom model's configured email field, including SQL NULL. They bind proofs to the current credential and email. They do not establish address ownership, send email or turn profile proofs into reset links. The original verified-contact flow retains separate enrollment and revocation semantics. Tokens use the framework's existing signer and local format, without claiming Django token interchangeability.

## UUID accounts

Use `install_uuid_users` and `install_uuid_profiles` on an appropriately migrated database. `UuidAccountManager.create_user` is a trusted provisioning API. Roles and password rules must come from the application. Enable UUID recovery by setting `PasswordResetViews.accounts` to `.UuidAccounts`. Call `set_verified_uuid_email` only after independently verifying the current contact. Both the standard reset endpoints and `AccountPages` use the encoded UUID, verified mailbox and existing session-backed password proof. Automatic login through the integer-only reset backend and custom profile names are intentionally unsupported in UUID mode.

`UuidUserAdmin` requires an active-only UUID `SessionIdentityBackend` and a trusted callback mapping each actor to a real integer audit identity. The test maps to ID 1 as the Django customization does and creates that row so FK checks can stay enabled. It never uses the callback's result as an authorization decision. UUID profile display and password change require an active staff superuser. The password write, audit record and session refresh share a transaction. The current browser's session key rotates after a self-change. Other sessions are rejected at their next authenticated lookup. The administrator API supports changing passwords, not disabling them. As with other account views, mount behind Gateway host validation, request limits and CSRF enforcement on HTTPS.

## Session attributes

`Session.attribute` and `set_attribute` offer typed property access for dynamic adapters. The private key remains read-only. Assigning the mapping item named `session_key` is independent. Native tests exercise database, indexed, cache-backed, file, path object, local cache and signed-cookie stores. Native session storage uses absolute epoch timestamps for both timezone configurations.

## Import

The fourteen source files are under `bundle/framework`. Check `files.txt` and `bundle.sha256`, then separately remove the six pending comments listed in `markers.tsv`. `markers.patch` is against 7786c02. No changes to hashers, package files or dependency versions.
