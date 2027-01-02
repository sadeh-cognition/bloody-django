# Importing Django accounts

Briar's default authentication service uses libsodium Argon2id. The Django compatibility APIs are opt-in. Use a separate, trusted database during imports. The ordinary login and account administration views do not automatically recognize imported PBKDF2 credentials.

## Passwords

`DjangoPasswords.new()` writes the Django 5.2 PBKDF2-SHA256 encoding through OpenSSL and verifies it with a libsodium constant-time comparison. Use `make_password(.Text(value))` or `make_password(.Bytes(bytes))` to encode a password, or `.Null` for an unusable password. For application accounts prefer the higher-level store below, which performs validation. Password hashing and verification need the `DjangoCrypto`, `PasswordEngine` and random service providers.

Set the desired work factor with `with_rounds()`. It defaults to one million iterations and accepts settings between one and four million inclusive. Historical encodings can specify fewer iterations. Larger values, malformed records and unknown algorithms fail verification. Plaintext is limited to 4096 bytes. Supported salts are ASCII, with no dollar signs, NUL or line breaks and at most 64 bytes. Always let the policy generate fresh random salts when issuing credentials. Use the low-level explicit salt argument only for interoperability tests.

`DjangoPasswords { accept_sha1: true }` enables reading historical PBKDF2-SHA1 records. `DjangoPasswords.ordered()` accepts an ordered list of supported hashers with SHA256 first. Use `verify_password()` to obtain validity and upgrade flags, or `check_with_setter()` to trigger an upgrade only on a valid password. Avoid logging plaintext, stored hashes, salts or callbacks' inputs. The dummy derivation and iteration gap handling reduce timing differences but do not guarantee uniform endpoint timing. Rate-limit authentication attempts and bound concurrent workers.

## One-time migration of older records

`DjangoPasswords.migrate_legacy()` is a separate, interactive import step for trusted source data. It accepts a plaintext supplied by the account owner, a historical salted MD5 or scrypt record, or an explicitly enabled PBKDF2-SHA1 record, and a replacement callback. On success the callback receives the original input. Use it to validate the current password policy and commit a fresh credential atomically. A callback error fails the operation. Reject the account if the write fails. The application must enforce account identity, attempt limits and transaction boundaries.

Keep this API out of public login handlers. In particular MD5 is unsuitable for password storage. Neither the default login service nor `DjangoPasswords.make_password()` issues MD5 passwords. The low-level scrypt compatibility API uses OpenSSL 3 with Django's 16384, 8, 5 defaults. It accepts a bounded subset of historical parameters and limits provider memory to 48 MiB per derivation. `DjangoScrypt.decode()` exposes metadata for the stored profile. Use `safe_summary()` for masked fields.

See also [UUID accounts, profile tokens and provisioning input](auth-bindings.md). Those reset tokens use Briar's own signing format.

## Database operations

* Install `auth_models()` and `auth_user_profile_model()` before constructing a `DjangoUserStore` from a file-backed `SessionDatabase`. The store validates new accounts using a `UserManager`. It rechecks active status and credentials on verification and uses a conditional update for work-factor upgrades. An upgrade leaves the password unchanged and does not fire the password-changed hook. Async variants open a separate connection in a scoped task. The store handles credentials, without issuing sessions or applying account authorization.
* `load_auth_fixture()` additionally needs `admin_user_dates()`. Use only trusted Django JSON fixtures. Imported flags can grant superuser access. Supply positive primary keys, explicit user/group fields, blank first and last names, empty permission arrays, text dates, and PBKDF2-SHA256 or disabled passwords. Membership keys can be integer IDs or one-part group natural keys. Inserts are transactional. Conflicts and unsupported fields fail the whole import. Each input must fit in one MiB and contain no more than 4096 objects.
* A migration can bind `HistoricalModel.user_manager()` to a captured `UserManager` marked for migration use. Its regular user creation method writes through the historical columns using Briar's standard password engine.
* `AsyncRequestUser` resolves a session once for a request using database backend names from trusted configuration. Release each returned shared handle and close the request cache. Create a fresh cache after a login, logout or identity change.
* `UserAdminPortal.routed_add()` selects a database using the router's read or write policy. Keep users, sessions, profiles and audit tables together in each database. Supply the normal CSRF and origin gateway. The handler also checks the submitted form token. Authenticated HEAD, OPTIONS and TRACE return status and headers with an empty body. Successful OPTIONS advertises GET, HEAD, OPTIONS and POST. TRACE never echoes a request. Responses use private, no-store caching, including authorization and token failures.
* `PermissionCatalog.create_permissions_using()` honors the explicit wrapper alias. It resolves content types on the same connection and supports up to 300 models and 300 missing permissions per transaction.

Django compatibility tests and JSON fixture examples are adapted from Django 5.2.20 under its BSD license. See [the license](../compatibility/LICENSE.Django).
