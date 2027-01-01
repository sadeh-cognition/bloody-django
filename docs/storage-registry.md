# Named storage and file references

Create an application-owned `StorageHandler` with an absolute, private working directory. Call `get(alias)` to initialize a backend once, then use that handle with the same handler for `save()` and `open()`. Keep a mutable handler alive for as long as you need in-memory files.

```blood
provide { std.sys.Host } {
    let registry = briar.StorageHandler.new("/srv/myapp",[
        briar.StorageDefinition { alias: "exports", backend: "django.core.files.storage.InMemoryStorage" },
    ])
    let handle = registry.get("exports")?
    let name = registry.save(handle,"report.csv",briar.ContentFile.text("region,total")?)?
    let stream = registry.open(handle,name)?
    assert stream.read_text()? == "region,total"
}
```

The two default aliases select local file storage under `media` and `static`. Their Django backend names are configuration keys. This registry handles local reads and writes. Static asset discovery and publication are separate operations. No module name is imported from configuration. The optional in-memory backend keeps each alias's mutable data separate.

Use `StoredFile.open_writer()` to explicitly replace a committed file. Close the writer to publish its buffer. Cache committed references with `StoredFile.cache()` and recover them with `StoredFileField.from_cache()`. The trusted local cache stores a typed JSON record with a table name, column, row ID and relative key. It uses the caller's validated model and storage definitions. This covers the cache round trip tested by Django without reading Python pickle data. Treat cached references as snapshots and reload authoritative rows before updates.

`MemoryFileField.create()` verifies the model field, prepares the in-memory file and inserts the chosen key in SQLite. It takes ownership of that operation and rejects an existing database transaction. A process restart loses the bytes while the database keys may still exist. Use durable storage for persistent media.

`FileStorage.save_file()` accepts a caller-owned regular file descriptor. `FileStorage.save_with()` lets trusted application callbacks check a named input and propose alternate keys after collisions. Candidate names pass the same path validation and exclusive-save rules as ordinary files.
