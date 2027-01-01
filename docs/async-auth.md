# Authentication with Blood tasks

`AuthTaskDatabase` names a migrated, file-backed SQLite store and its model
backend. Install the ordinary auth tables and `backend_session_model()`.
Use `AuthTaskSession` with a caller-provided task pool, filesystem, clock,
randomness and password engine. Operations open and close a connection on
the worker. Only the result and an opaque key cross back to the caller.

Use `aauthenticate` to verify credentials before `alogin`. An explicit User
or authenticated fallback is trusted application input. Never construct it
from unverified request fields. The fallback warning is available in
`state.warning`. Credentials and session keys should be excluded from logs.

`aget_user` clears a stale session key. `alogout` deletes the database
session. `aupdate_session_auth_hash` rotates an existing active session for
the same account. A privileged password reset through `UserManager`
invalidates all existing sessions and requires a fresh login.

The test client exposes `asession`, `alogin`, `aforce_login` and `alogout`.
Force login is a fixture operation. The task adapter supports one model
backend and rejects inactive users. The Django test requiring a second
backend that allows inactive users remains pending.
