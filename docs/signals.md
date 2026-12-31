# Application signals

Use a [signal](../framework/signals.blood) to let several parts of an application respond to one event. The application owns the subscriptions, decides when to send the event and passes a mutable state value to the receivers.

For example, the following receiver records cache keys for the application to refresh after saving a note. In a generated Notebook project, place the example in `app/signals_tests.blood` and run `blood test --frozen app/signals_tests.blood`.

```blood
namespace site

priv fn refresh(mut keys: Vec<str>, sender: str, id: u64) -> Result<str, str> {
    keys.push("$sender/$id")
    .Ok("queued")
}

test "a saved note schedules a cache refresh" {
    let saved = briar.Signal.new<u64, Vec<str>>()
    assert saved.connect("cache.refresh", refresh, .Some("notes"))
    let keys: Vec<str> = []
    let replies = saved.send("notes", 42, mut keys)?
    assert replies[0].result == .Ok("queued")
    assert keys == ["notes/42"]
    assert saved.disconnect("cache.refresh", .Some("notes"))
}
```

## Subscriptions

- `Signal.new<Event, State>()` creates an empty dispatcher. Event and state types must satisfy `std.Storable`.
- `connect(uid, receiver)` listens to every sender. Pass `.Some("notes")` as a third argument to listen only to that sender. Matching is case-sensitive.
- A dispatch ID is unique within one signal and one sender filter. Empty or duplicate IDs return `false` and leave existing registrations unchanged.
- `disconnect(uid, sender)` removes that exact registration and reports whether it existed. Omitting the sender targets only the all-senders registration. Reconnecting appends the receiver to the end of the sequence.

## Dispatch and errors

Receivers run synchronously in registration order. Each receiver is a function of type `fn(mut State, str, Event) -> Result<str, str>`. Return `.Ok(message)` for success or `.Err(reason)` for a recoverable failure.

`send(sender, event, mut state)?` returns the ordered replies on success. It stops at the first failure and reports a `SignalFailure` carrying the receiver's `uid` and `reason`. Changes already made to state remain visible. `send_robust` continues after a failed receiver and returns every `SignalReply` with its `uid` and `result`. Neither mode recovers from runtime traps.

Blood's stored functions cannot capture local variables or declare additional services or failures. Pass the required state explicitly. Receivers can collect work for the caller to persist or submit to a task queue. The dispatcher has no global registry, automatic ORM hooks or background execution. For work that depends on a committed write, send the event after the transaction succeeds.

[Native tests](../framework/signals_tests.blood) cover ordering, sender filters, registration identity, removal, reconnection and failure behavior.
