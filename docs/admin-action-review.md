# Admin action review

`AdminActionReview` is an opt-in controller for an existing `AdminSite`. It enables bulk actions, including a reviewed delete action that can follow registered SQLite cascades. Use it only on a site where these operations belong. Existing `AdminSite.view()` callers keep their previous behavior.

## Registration and dispatch

Create the registry and register each model first. Configure extended actions on the controller, then use its `view()` for admin routes after your existing route resolution, authentication cookie and CSRF middleware. The request uses the staff `sessionid` cookie. Also include `session_model()` in the application schema for one-shot messages kept in the separate `briar_session` cookie.

```blood
priv fn notify_staff(selection: AdminSelection) -> AdminActionOutput {
    let count = selection.rows.len()
    let message = EmailMessage.new("Review requested",.Some("$count records are ready."),
        "admin@example.org",["review@example.org"])
    .Mail(move message)
}

// Inside application setup, after registering the subscriber model.
let controller = AdminActionReview.new(site)
controller.configure(subscriber,AdminActionOptions {
    actions: [AdminReviewAction {
        name: "notify_staff", description: "Notify reviewers",
        permissions: ["change"], run: notify_staff,
    }],
    form: AdminActionForm { media: FormMedia.new([],["admin/review.js"]) },
})?

// Inside a request handler with the usual admin effects and error handling.
let result = controller.view(request,mut db,mut outbox)?
let response = AdminActionPage.to_http(move result)?
```

A handler receives the authorized actor, model, selected rows and query parameters. `.Mail` prepares a MIME message in the caller's `MailOutbox` after the action transaction returns. It sends no external email. The caller owns delivery, retries and outbox lifetime. `.Download` returns a one-pass `StreamingHttpResponse`. Read `result.stream` directly for a streaming transport or use the bounded `to_http` adapter for a buffered server. `.Response` returns a custom HTTP response. `.Done` and successful mail actions redirect to the filtered changelist.

The controller keeps existing action ordering and permission checks. The `index` form field selects the active action when two controls post values. The controller applies changelist filters and search to a maximum of 500 selected records. Missing selections and unavailable actions redirect with a warning that the next successful changelist request consumes. Configure site-wide scripts using `controller.media`. Model-specific assets come from `AdminActionOptions.form.media` and appear only when the form renders. Applications supply their own static assets, including jQuery if configured.

## Deletion and history

The preview resolves registered foreign keys, protected objects and delete permissions using the existing deletion collector. Unregistered dependents and unsupported relationships block deletion. A missing primary key can produce an empty preview. The confirmation form carries raw selected keys and a stamp of the actor and collected row fingerprints. Send that form back unchanged through normal CSRF checks. Permission changes, stale records or a modified collection prevent deletion.

The controller logs all selected roots in one SQL insert and deletes the roots in the same transaction. SQLite applies authorized cascades. An error rolls back both the writes and the log. `AdminActionPage.log_batch_size` records the SQLite change count of the history insert. The optional `delete_queryset` callback returns `.Deny` or `.Allow(message)` before the write. The framework executes the deletion and stores the message in the log. This hook cannot substitute arbitrary SQL. `get_deleted_objects` customizes preview labels while retaining the original authorization and collection checks. Set `change_url: false` for a model whose change endpoint should return 404.

## Popup responses

Successful popup adds, changes and deletions produce a real `TemplateResponse`. Register custom templates on `controller.templates` using the model, application or global name, in that priority order. The built-in fallback is `admin/popup_response.html`. It embeds HTML-escaped JSON from `popup_response_data` and loads `/static/admin/js/popup_response.js`. Serve `admin_action_popup_script()` at that path or provide a custom template and client. The supplied script sends a `briar.admin.popup` message to a same-origin opener. The opener should verify the event origin and source before applying the returned data.

## Test scope

The named tests adapt 23 previously pending methods in Django 5.2.20's `admin_views.test_actions`. They exercise route resolution, form decoding, staff sessions, real SQLite writes and rollback, template rendering, one-pass streaming, form media and a local MIME outbox. They use a linked subscriber table for the inherited model, an explicit form submission stamp for reviewed deletions and SQLite change counts for the bulk-log assertion. The [browser smoke test](../compatibility/popup_smoke.py) separately builds a [Blood renderer](../scripts/popup_probe.blood) and loads its HTML and script in Chromium with intercepted requests. For adds, edits and deletes it checks that the same-origin opener receives exactly one message matching the supplied data and observes the popup close. It runs with the other browser checks.
