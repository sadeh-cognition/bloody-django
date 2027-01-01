# Messages across requests

Use [MessageStorage](../framework/messages.blood) to show a confirmation after a redirect or carry a warning through several requests. By default, messages live in the visitor's [server-side session](sessions.md) under the reserved key `_messages`. Install `briar.session_model()` in the application's migration history first. The authenticated user and the message queue have separate lifetimes.

## Send and display a message

The following view handles two routes. Call the POST branch after a successful change. The GET branch displays the messages and marks them as consumed.

```blood
pub fn preferences(req: briar.WebRequest, mut db: bsqlite.Database) -> http.Response
    needs { std.sys.Fs, std.sys.Random, std.sys.Clock }
    fails { bsqlite.Error, briar.MessageError, briar.TemplateError } {
    let session = briar.Session.from_request(req, mut db)?
    let messages = briar.MessageStorage.from_session(mut session)?
    if req.method == .Post {
        messages.add(.Success, "Preferences saved.", "preferences")?
        return messages.finish(mut session, mut db, briar.redirect_to("/preferences/"))?
    }
    let ctx = briar.Context.new()
    messages.context(mut ctx)
    let source = r#"{% for m in messages %}<p class="{{ m.tags }}">{{ m }}</p>{% endfor %}"#
    let body = briar.render_template(source, ctx)?
    messages.finish(mut session, mut db, briar.page(200, move body))?
}
```

`messages.finish` updates the queue and calls `session.finish` once. When a middleware layer already owns the session, use `messages.update(mut session)` before that layer finishes a successful response. A 5xx response does not consume stored messages or persist new ones.

## Reading and consumption

- `read()` returns messages in insertion order, including messages added earlier in the current request. Reading again in the same request returns them again.
- `context(mut ctx)` reads the queue and supplies `messages` and the numeric constants `DEFAULT_MESSAGE_LEVELS.DEBUG`, `.INFO`, `.SUCCESS`, `.WARNING` and `.ERROR`. Prepare this context when displaying the messages. Calling it marks the messages as read even if the template omits the loop.
- `len()` and `is_empty()` leave the queue unread. A redirect that does not read the queue preserves earlier messages, then appends any new ones. Only messages added after the most recent read survive a successful update. To keep everything explicitly, set `messages.used = false` before updating.
- Existing code using the lightweight `briar.Messages` queue can copy its entries using `messages.extend(queue)?`.

## Levels and tags

| Level | Number | Default tag |
| --- | --- | --- |
| `.Debug` | 10 | debug |
| `.Info` | 20 | info |
| `.Success` | 25 | success |
| `.Warning` | 30 | warning |
| `.Error` | 40 | error |

The minimum defaults to 20. Pass `briar.MessageOptions { minimum: 10, tags: [(40, "danger"), (29, "notice")] }` to `from_session` to change it. `set_level(.Some(30))` overrides the threshold for this request. `set_level(.None)` restores the configured threshold. Use `add_at(29, "Review requested")?` for a custom level. Empty and below-threshold messages are ignored.

Loop variables expose `message`, `level`, `level_tag`, `extra_tags` and `tags`. Extra tags precede the level tag, separated by a space. An empty override suppresses the default tag. Templates escape text and tags by default. To defer translation until reading or saving, call `messages.localize(catalog, language)` and `messages.add_translated(.Info, id)?`.

Disabling storage with `enabled: false` causes additions to fail with `MessageError.MissingStorage` unless the last argument to `add` is true. Invalid session data returns `MessageError.InvalidData`.

## Signed cookies and overflow

[MessageCookie](../framework/message_cookie.blood) uses the timestamp signer and a dedicated salt. Provide `PasswordEngine`, `SignatureProvider` and the system clock. Use an application secret and HTTPS. Cookies are signed, compressed where beneficial and readable by the recipient. Keep private data in the server-side session.

~~~blood
let codec = MessageCookie.new(key)?
let inbox = codec.load(req.cookie("messages"),mut session)?
inbox.storage.add(.Success,"Saved")?
let jar = ResponseCookies.new()
let rejected = codec.save(mut inbox,mut session,mut jar)?
~~~

Apply `jar` to the outgoing response and persist the session. Skip both storage updates on a failed response. Call `read()` or `context(mut context)` on the storage to consume the current prefix. Saving again after consumption clears the used backends and retains newer entries.

The default byte budget for the signed token is 2,048. Fallback mode stores the oldest messages in the cookie and the rest in the session. Only a verified continuation triggers a session read. The cookie-only configuration keeps the newest entries and returns any dropped messages in `rejected`. Invalid or expired tokens are discarded on save. A disappearing cookie cannot identify overflow. This format is specific to Briar. Do not mix storage policies in a single message queue.

Use `Message.trusted_html` only for application-controlled markup. `enqueue` preserves its trust marker in both storage types. Untrusted text and tags are escaped. `storage.success` accepts named `%(field)s` values from a cleaned field collection. `MessageLevelTags.reset` defers the next settings lookup until the first tag is read.

Run `blood test --frozen --engine native message*_tests.blood` from `framework/`. The [request tests](../framework/messages_http_tests.blood) use a temporary SQLite database, real CSRF form submissions and the in-process HTTP client.
