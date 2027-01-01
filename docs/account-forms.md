# Account forms and registration pages

These APIs use the existing SQLite user store, password engines, sessions and recovery flow. They complement the built-in authentication views. A form validates data and a view controls the HTTP response. Only the application's trusted authentication layer should establish a session.

## Signing in

```blood
let form = AuthenticationForm.new()
form.bind_request(mut db,mut request)?
if form.is_valid() {
    let user = form.get_user() ?? fail AuthFormError.Invalid
    // Apply the application's session and backend policies for this user.
}
```

A field argument to `AuthenticationForm.new` supplies the username column's length. An unspecified limit uses 254. The database must expose the standard `auth_user` columns. An application with an integer username column can use `bind_integer(mut db, number, password)`. The cleaned username then retains its integer type, including zero. Ordinary POST values use `bind` or `bind_request`.

`AccountLoginPolicy.confirm` can return a rejection message after credentials match. To let that callback decide about disabled accounts, the application must also set `include_inactive`. Session and backend checks still apply. The optional request-local `failed` handler receives the original mutable request after a failed credential lookup in `bind_request`. Never log the body, password or cleaned credentials. Keep login attempts rate limited at the application boundary.

## Creating and editing users

```blood
let signup = UserCreationForm.new([
    FormField { name: "username" },
    FormField { name: "email", kind: .Email },
])
signup.bind(mut db,request.post.entries())?
if signup.is_valid() {
    let created = signup.save(mut db)?
    let contact = account_attribute(mut db,created,"email")?
    // Send a verification challenge before enabling recovery for this address.
}
```

Install `account_attribute_model()` before using extra scalar fields. Use trusted field definitions. An email profile attribute keeps the local part's case and normalizes its domain. It never grants access to account recovery. The normal password policy applies unless the application explicitly supplies different `RegistrationOptions`. Optional empty passwords create unusable credentials. Omitting the login field requires a server-assigned name at save time. Login names use the existing account validator and the 150-byte limit. Duplicate detection uses SQLite NOCASE, with ASCII case matching.

For organization membership install `account_organization_model()` and `account_membership_model()`. Call `signup.allow_organizations(choices)` before binding, passing only trusted choices available to the caller. The form saves the new user, profile and selected memberships in a single transaction. Membership adds no framework permissions.

`UserChangeForm.load(mut db,actor,target)` checks that the authenticated actor is an active superuser. Bind submitted values, inspect `is_valid()` and call `save(mut db,actor)`. Saving rechecks authorization, the original name and the original credential, ignores password submissions and revokes sessions on rename. Use `as_p()` or `as_table()` in authorized admin pages. Treat all initial, field and cleaned data as private because they can contain the stored hash. `ReadOnlyPasswordHashWidget` masks the salt and hash and displays recognized Argon2id or legacy PBKDF2 metadata. It never verifies legacy credentials.

## Rendering the account views

```blood
let pages = AccountPages {
    reset: PasswordResetViews { mail: mail_config },
    hosts: ["accounts.example.org"],
    site_title: "Account settings",
}
let result = pages.dispatch(request,mut db,tokens,mut logger)?
```

Mount `account_routes()` and run the gateway's method, host, transport, body and CSRF checks before dispatch. Configure the mail domain independently. Send `result.messages` through a private mail backend and return only `result.response` to the browser. The existing recovery flow requires HTTPS and exchanges a valid link for a short-lived session and redirect. The adapter accepts canonical positive decimal IDs or their unpadded URL-safe base64 form. UUID and composite keys require different storage support.

Set `pages.username_hint` to `.Username`, `.VerifiedEmail` or `.Omit`. A hint is emitted only after the session and token pass verification. Register templates through `pages.templates.add`. Use `registration/password_reset_form.html`, `registration/password_change_form.html` or `registration/<route-name>.html` for the other routes. Context variables include `title`, `error_prefix`, `site_title`, `username_hint` and the trusted framework-generated form HTML in `content`. Keep autoescaping enabled and treat template authors as trusted.

The tests adapt Django 5.2.20's auth form, template and view cases to Blood's typed fields and callbacks. They exercise live SQLite stores, generated HTML, real password validation and token transitions. Custom account fields are modeled as scoped attributes or configured username columns. The API does not import Python models or provide global Python signals.
