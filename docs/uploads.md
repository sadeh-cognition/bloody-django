# Private uploads

[PrivateUploadStore](../framework/private_upload.blood) saves one validated multipart file at a time. Keep the directory exclusive to this application and outside any public static or media root. Provision a private Linux directory before deployment, for example with mode 0700 owned by the service account. The application needs `std.sys.Fs` and `std.sys.Random` from the host.

```blood
let store = briar.PrivateUploadStore.new("/srv/app/private-uploads", 524288)?
let field = briar.FileField { name: "document", extensions: ["txt", "pdf"], max_length: 120 }
let record = store.save(req.files, field)?
```

Use a CSRF-protected POST endpoint and check upload permission before saving. `req.files` comes from the Gateway multipart parser. Select one field by its form name. Missing, duplicate and disabled controls fail explicitly. The field checks the display name length, extension and empty-file policy. The store also bounds the payload in bytes. Use `Settings.max_body` for the whole multipart message, including headers and form controls. The default for both byte limits is 1 MiB. Parser and storage buffer their input in memory.

Files are created exclusively with owner-only permissions using 24 random bytes encoded as a 48-character lowercase hexadecimal key. A collision fails without replacing a file. The original filename and client MIME type do not determine the path. Store the returned `StoredUpload` record with the owner's account and access policy. It includes `key`, `filename` and `size`, and supports `std.json.encode` and `std.json.decode<StoredUpload>`. If saving the record fails, remove the orphan with `store.delete(record.key)?`. Database and disk changes are independent.

## Downloads

Look up the trusted record by an application identifier, authenticate the caller and check permission to read that specific record. Then return `store.attachment(record)?` from the view. A key alone grants no permission. Never reconstruct the record from form data. The response checks the recorded size and sends the bytes as an attachment with an encoded filename, generic binary content type, `nosniff` and `private, no-store`. The size check cannot detect same-size changes. Use `store.open(key)?` to obtain a read-only [ContentFile](files.md) snapshot. Deletion by key tolerates an already missing file.

Keep filesystem ancestors under trusted control. [FileStorage](files.md) checks paths, symlinks and hard links, but cannot prevent another process from swapping a directory during a call. File extension and MIME labels cannot establish whether the contents are safe. Add application-specific content checks, quotas and retention policy as needed. This module installs no public routes, ownership model, malware scanner or cleanup job.

## Browser labels and tests

The Gateway strips browser paths and rejects malformed multipart headers. For sites that accept HTML character references in filenames, provide `briar.SanitizeUploads` after the application Site provider. It decodes entities, strips directory prefixes again, removes control and direction characters, and rejects invalid labels before a view receives any files. Apply it once. Escape labels when rendering them as HTML. Programmatic `UploadedFile.new(field, name, bytes, content_type)` applies the same normalization to the supplied name. Avoid decoding an already-normalized name a second time.

[TestClient.submit_files](../framework/private_upload_client.blood) accepts the target path, the rendered CSRF form, text pairs and files. It builds a multipart body with a random boundary and sends the form's token in the configured CSRF header. The request travels through the usual Gateway. To send intentionally malformed framing, use `TestClient.request` directly.

```sh
cd framework
blood test --frozen --engine native private_upload*_tests.blood
```

The tests use a private in-memory filesystem for storage and read the native test source for the simple-upload fixture. The named Django ports exercise filename sanitization, path stripping, content round trips, UTF-8 filenames and quoted and unquoted RFC 2231 filename parameters. The Unicode and traversal fixtures use named storage to verify the resulting filesystem paths separately from the opaque-key endpoint. The tests do not establish parity for Django's upload handler chain, model file descriptors, temporary file streaming or multipart error recovery.
