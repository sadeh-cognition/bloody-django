# In-memory file storage

Use `InMemoryStorage` for temporary content owned by one process. Its default payload budget is 8 MiB across the store. A separate cap allows 16,384 directory and file entries including the root. Timestamps use the caller's clock. Saving a new file requires a random source for storage identity and collision suffixes. Use the host random source in applications.

```blood
provide { std.sys.Host } {
    let store = briar.InMemoryStorage.new()
    let name = store.save("reports/a.txt",briar.ContentFile.text("Draft")?)?
    let copy = store.save("reports/a.txt",briar.ContentFile.text("Copy")?)?
    assert name != copy
    let edit = store.open_handle(name,.Text)?
    edit.write(mut store,"Final")?
    edit.close()
    let reader = store.open_handle(name,.Text)?
    assert reader.read(store)? == .Text("Final")
    reader.close()
}
```

Use the key returned by `save()`. A name collision inserts an underscore and seven random characters before the extensions. A character limit supplied to `save()` also reserves room for the suffix. A directory at the requested key raises `FileError.Directory`. The `open()` API returns a detached ContentFile snapshot. Saving a snapshot with the same name creates a separate entry.

Use `open_handle()` for writes to an existing file. Pass the original store to each operation. Each cursor tracks its own byte offset. The modes `.Text` and `.Binary` require an existing file. The modes `.CreateText` and `.CreateBinary` additionally create missing files. As in Django's in-memory backend, opening an existing node starts at byte zero and leaves its contents intact. All handles allow writes with explicit mutable access to the store. Successful writes are immediately visible through the store and other cursors. Closing a cursor invalidates it. Removing and recreating a path invalidates earlier cursors.

Calling `delete()` on a directory removes its descendants. Use `save_staged()` with a private StagedFile to consume the staging path only after the new entry fits. The in-memory store provides no durability or synchronization across processes.
