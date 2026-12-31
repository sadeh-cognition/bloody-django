# Files and named storage

Use [ContentFile](../framework/files.blood) for bounded binary or UTF-8 content and [FileStorage](../framework/files_storage.blood) for named files beneath a private application directory. Both use Blood values and services. Tests provide `std.sys.MemFs` for isolated in-memory storage, and the application can provide `std.sys.Host` for disk storage.

```blood
provide { std.sys.MemFs, std.sys.Random.Fixed } {
    let store = briar.FileStorage.new("/app/exports", "/media/", false, 1048576)?
    let data = briar.ContentFile.text("region,total\nNord,12\n")?
    let key = store.save(.Some("reports/weekly.csv"), data)?
    let copy = store.open(key, true)?
    defer copy.close()
    assert copy.text_lines()? == ["region,total\n", "Nord,12\n"]
    assert store.url(.Some(key.clone()))? == "/media/reports/weekly.csv"
}
```

The example uses a deterministic random service for tests. Use the host random service when handling actual files. Set the root to an absolute, application-owned Linux directory. Keep it outside static and executable directories. No HTTP view or access permissions are created by supplying a base URL.

## Reading and writing

- `ContentFile.new(bytes)` and `ContentFile.text(text)` create writable buffers. `uploaded.content()` and `store.open(key)` return read-only snapshots. The default limit is 8 MiB per file. Configure a separate limit on the multipart parser before accepting a request.
- `read()` returns `.Bytes` or `.Text` according to the open mode. `read_bytes(count)`, `read_text()`, `write(bytes)`, `seek(offset)`, `tell()` and `size()` use byte positions. A write replaces bytes from the cursor and can extend the buffer up to its limit. Text writes must preserve UTF-8 boundaries. `close()` disables I/O until `open()` resets the cursor.
- `next_chunk()` advances from the current cursor in chunks of up to 64 KiB by default. `lines()` and `text_lines()` rewind, retain CR, LF and CRLF terminators, and return at most 65,536 lines by default. The whole source file is buffered. This API is designed for bounded content and does not stream files directly from disk.

## Names and persistence

- For untrusted uploads, [UploadedFile.save](../framework/upload_storage.blood) retains its existing opaque random keys. If the application needs a readable filename, [FileField.generate_filename](../framework/files_names.blood) accepts a destination prefix or a name callback and validates the resulting relative path. A filename or extension cannot establish media type or safety.
- `save(.Some(key), content)` writes the entire buffer, irrespective of the cursor. Pass `.None` to use the content's name. Save the returned key since collisions can add a seven-character suffix. `available_name()` is a preview and reserves nothing. Default writes use exclusive creation with up to 16 attempts. A successful exclusive create does not guarantee atomic visibility to concurrent readers during the write. Only opt into replacement with the third constructor argument when the application controls the destination. That mode uses the filesystem provider's replacement operation.
- `exists`, `size`, `path`, `listdir` and `delete` accept relative keys. Deletion ignores a missing file and refuses to recursively erase a directory. Listing materializes the provider's directory entries, so keep directories small. The storage layer has no aggregate disk quota.
- Keys are limited to 4,096 bytes, 32 components and 255 bytes per component. Absolute paths, parent traversal, drive prefixes, control characters, detected symbolic links and multiply linked regular files are rejected. The root and its parent directories must be trusted, and other processes must not be allowed to replace path components during an operation. These path-based checks do not isolate an adversarial concurrent filesystem writer.
- URL generation encodes the relative path beneath a configured root-relative or HTTP(S) base. Never use a generated URL as proof that the file exists or that the visitor may access it.

## Verification

Run `python3 scripts/check_storage.py` from the repository root for a disposable Linux filesystem test covering owner-only permissions, collisions, links, replacement and cleanup. Run `blood test --frozen --engine native files*_tests.blood upload_tests.blood` from the framework directory. The native suite includes adaptations of Django 5.2.20 file, filename and storage tests. Blood uses scoped cleanup in place of Python context managers and buffered writes followed by save in place of open writable filesystem handles. OS-level locks, temporary-file lifetimes, remote object stores, image decoders, lazy model field descriptors and a storage registry are outside this API.
