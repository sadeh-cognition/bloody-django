# Administrative bulk actions

Existing sites must explicitly enable actions. Register a model, then call `site.enable_actions()` for the standard delete action. Adding a site or model action also enables the standard action on registered models. Call `site.disable_action("delete_selected")` after enabling actions to remove it. Only staff with the appropriate permission can use a write action.

```blood
priv fn mark_reviewed(_selected: AdminSelection) -> AdminEffect {
    .Update([("state","reviewed")])
}

let action = AdminAction {
    name: "mark_reviewed", description: "Mark reviewed",
    permissions: ["change"], run: mark_reviewed,
}
site.set_actions(record,.Some([action]))?
```

Use `add_action` for site-wide operations. Per-model actions replace global entries by name. An empty local list retains the site defaults. Passing `.None` to `set_actions` removes all actions for that model. Popup views omit actions. Permission names use the existing table namespace. For example, `"publish"` checks `article.publish` on the article table. The user needs at least one of the specified permissions. Write effects also require the underlying change or delete grant, even if a custom action omits its permission list.

## Selection and writes

The action form submits through the normal admin route and Gateway CSRF checks. Each action reloads the staff session and grants under the database writer lock, applies list search and filters, and fetches the selected IDs in ascending order. Duplicate, malformed or missing IDs and selections outside the visible query are rejected. A caller can use `select_across=1` for the whole matching set. Both paths are capped at 500 rows. Use smaller selections for larger collections. The HTTP form lists explicit row checkboxes.

Trusted callbacks receive a snapshot of the actor, model, selected rows and query parameters. They can return a prepared response, no changes, one update for the selected rows, or a request for deletion. Updates use model forms and respect excluded and read-only columns. Return only non-sensitive information from a custom response. Rows can contain fields that the list does not display.

Deletion asks for confirmation with the explicit IDs and a fingerprint of the rows. The confirmation recomputes the selection, permissions and fingerprint. A changed row, dependent foreign key or stale selection returns HTTP 409. This implementation refuses dependent bulk deletes, including cascades. Use an application-specific workflow for them. The fingerprint detects concurrent changes. Authorization comes from the session and permissions. Database writes and history records commit or roll back together. The callback has no transport or database capability. Applications needing durable notifications should implement a separate transactional queue.

Run `blood test --frozen --engine native admin_actions_tests.blood` in the framework directory.
