# File fields and staged uploads

Use a private, application-owned storage root. Keep the root, its ancestors and all directories below it out of reach of untrusted writers. Path checks reject traversal, links and unsupported files. Checks and changes are separate filesystem operations. Another process with write access could change a directory between them.

## Set Unix permissions on new uploads

On Linux, use `PosixFileStorage` with an application-owned directory tree.
The application package must opt into `ffi: Ffi {}` in `app/package.blood`
and provide `std.os.Libc` alongside `std.sys.Host`. Generated applications
leave this capability off by default. See the [standalone upload test](../scripts/consumer_upload_tests.blood)
for a working example.

~~~blood
provide { std.sys.Host, std.os.Libc } {
    let modes = briar.UploadModes { file: .Some(384),directory: .Some(448) }
    let store = briar.PosixFileStorage.new(upload_root,modes)?
    let name = store.save("reports/summary.txt",briar.ContentFile.text("private report")?)?
}
~~~

These decimal modes correspond to `0600` and `0700`. The adapter uses
file descriptors to set permissions on new items and leaves existing
directories and the process creation mask alone. Keep writing through the
adapter. Its `storage()` view returns a basic store without this mode policy.

## Save a relative key with a model

Inside a scope providing the filesystem, random source and an open SQLite database, create a field specification and use its text column in the model.

~~~blood
let store = FileStorage.new(upload_root,"/media/")?
let spec = StoredFileField {
    storage: store.clone(),
    upload_to: .Directory(std.path.OsPath.from_str("documents")),
    max_length: 512,
}
let model = Model { table: "documents",fields: [spec.field()] }
model.create(mut db)?
let row = spec.bind(model)?
row.assign("report.txt",ContentFile.text("example")?)?
let id = row.save(mut db)?
let saved = spec.load(model,mut db,id)?
let reader = saved.open()?
assert reader.read()? == .Bytes(std.bytes.of_str("example"))
reader.close()
~~~

Create the table once, or use migrations. Assigning buffers the file until save. The first save creates a row. Later saves update that row. The insert writes a single column, so other required columns need database defaults. A field declared with `default_name: .Database("defaults/report.txt")` uses the SQL default on insert. `.Value(...)` supplies a value in the application. Neither default creates the file.

Use a direct folder, a name-to-path function, or a randomized function receiving the name and a fresh token. The optional valid-name callback only rewrites the leaf. The result is checked before use. `StoredFileField.with_storage` accepts a factory returning a concrete store. Overwriting stores are refused for model writes. A colliding filename gets a new key. Check the returned row's name after saving.

Deleting a row or replacing a key preserves prior files because keys can be shared. If an SQL statement fails during save, the method attempts to remove its new file. A process crash, a later rollback of an outer transaction or cleanup failure can leave an orphan. Plan reconciliation against committed rows. There is no distributed transaction covering files and SQLite.

## Direct file operations

- `store.named(key)` and `store.named_path(path)` bind a relative path to its storage root. Use `save()` for collision handling. `open_writer()` explicitly overwrites the named file on close, even on a collision-avoiding store. Its bounded buffer is written in place. A failed write can leave partial content.
- `store.stage(content)` creates a private temporary file and an independent readable view. Call `close()` on every exit. Pass false for delete-on-close only when a later reopen is needed and then call `discard()`. A successful `publish(destination)` removes the temporary path and retains the caller's readable view. A cleanup error can occur after the destination has been created.
- `file_move_safe()` defaults to an exclusive destination copy. Overwrite tries rename first, then stages a bounded copy in the target store. A failed source removal can leave both files. Copying does not preserve platform metadata. `file_lock()` uses advisory descriptor locks. A false return signals nonblocking contention. Always close the descriptor returned by `lock_handle()`.
- `delete_tree()` is explicit, recursive and irreversible. It checks a bounded plan first, with a default of 4,096 entries. Removal is not atomic. Ordinary delete accepts only a file or an empty directory.

## Site options and object stores

`StorageOptions.resolve(defaults,cwd)` uses explicit overrides before current site settings. Supply an absolute working directory, including in memory. Resolve again when settings change. A named URL route is reversed when creating a URL. Permission modes are metadata. The private filesystem adapter rejects mode overrides. The deconstruction tuple represents explicit filesystem constructor arguments and cannot export a deferred route.

`ObjectStorage` is an in-memory, byte- and count-limited backend for opaque keys. It retains spaces and backslashes in accepted keys. It has no network or cloud service integration. For custom backends, `save_checked` validates the proposed name, available name and returned name. Backends remain responsible for their own write safety and cleanup if their return value is invalid.

## Verification

Run the following checks from the framework directory on Linux.

~~~sh
blood check --frozen files_bound*.blood
blood lint --frozen files_bound*.blood
BLOOD_NO_VERDICT_CACHE=1 blood test --frozen --engine native files_bound*.blood
~~~

The tests open two independent descriptors for shared and exclusive lock contention. They use private directories for host writes, the in-memory filesystem for tree removal and an in-memory SQLite database for row persistence. The filename tests exercise custom backend callbacks at each validation boundary. Additional native regressions cover a failed SQL insert with a filename collision, unsupported permission options and object-size limits.

This API does not provide Python class-based storage dispatch, process-wide umask management, race-free filesystem operations against malicious local writers or automatic cleanup of unreferenced media.
