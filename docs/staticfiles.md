# Find and collect static files

Use `briar.StaticSettings` to collect public files from project directories and applications at build time. The existing `StaticFiles` registry and Polls command continue to handle explicitly registered assets. Applications can use the following APIs without a new command-line entry point.

## Build a release directory

Configure absolute paths in an application-owned directory. Give the build process exclusive write access to the inputs and output, including their ancestors. Use a fresh release directory for each deployment.

```blood
provide { std.sys.Host } {
    let settings = briar.StaticSettings {
        dirs: [
            briar.StaticLocation { root: "/srv/catalog/assets" },
            briar.StaticLocation { root: "/srv/catalog/icons", prefix: "icons" },
        ],
        apps: ["/srv/catalog/polls"],
        root: .Some("/srv/catalog/dist"),
    }
    let report = settings.collectstatic(briar.CollectOptions {
        ignore: ["*.map","*/vendor/*.js"],
        manifest: true,
    })?
    let urls = briar.StaticUrls { manifest: report.manifest }
    let context = briar.Context.new()
    urls.bind(mut context)
    let link = briar.render_template("{% load static %}{% static 'css/site.css' %}",context)?
}
```

With a source file at `/srv/catalog/assets/css/site.css`, this writes the original file, a copy named with its content fingerprint, and `staticfiles.json`. Serve the release directory at `/static/` on your web server. The template renders the versioned URL. Deploy the finished directory as a unit. Individual files are replaced atomically but a failed build may leave a partially populated directory.

### Diagnosing a lookup

- `settings.check_settings()` checks the static and media configuration. `settings.check_finders()` returns structured errors and missing-directory warnings. `settings.set_dirs_json(raw)` accepts a JSON array of absolute paths or pairs of prefix and path. `briar.check_static_storages(aliases)` checks for the staticfiles alias.
- `settings.findstatic(["css/site.css"],2)?` returns the matching paths and locations searched. Verbosity zero gives only matching paths. Pass `true` as the third argument to stop after the first match.
- `briar.find_static(settings.finders()?,"css/site.css",true)?` returns a structured search result. `StaticFinderRegistry.new(settings)` resolves the three built-in Django finder names with a cache local to that settings snapshot.
- Search follows `dirs` in order, then each app's `static/` directory, then optional `public_storage`. Only use public_storage for a trusted tree of public assets. Keep uploads separate. The first matching name wins. The report lists later duplicates in `shadowed`.

### Collection options

Use `settings.list()?` to enumerate candidates. `dry_run: true` computes a collection plan, including fingerprints if enabled, without writing or creating directories. `copied` and `pruned` then describe planned work. Verbosity can be zero for silence, one for a summary, or two for file details. A `confirm` callback receives the prompt before an existing nonempty destination is overwritten. Only the exact response `"yes"` permits the write.

The default exclusions are dot names, backup names ending in `~`, and `CVS`. Additional case-sensitive patterns support `*` and `?` and match basenames and relative file paths. Set `default_ignore: false` only after reviewing the entire tree for secrets. Collection checks for overlapping locations, aliases, parent traversal, symbolic links, hard-linked files, and output collisions before publishing. The default limits are 10,000 directory entries, 16 MiB per file, and 256 MiB of selected inputs. The build holds those inputs in memory. Directory listings and manifest serialization also use memory.

With `manifest: true`, the additional option `prune: true` removes obsolete files only when their content still matches the previous Briar manifest. Modified files and unrelated names are preserved. Pruning needs trusted, exclusively managed build directories. Keep old releases available while clients may still request their URLs.

## Load a manifest at startup

```blood
provide { std.sys.Host } {
    let store = briar.StaticManifestStore { root: "/srv/catalog/dist" }
    let manifest = store.load_manifest()?
    let urls = briar.StaticUrls {
        base: "https://cdn.example.com/assets/",
        manifest: .Some(manifest),
    }
    let stylesheet = urls.url("css/site.css")?
}
```

The loader reads Django version 1.0 and 1.1 path mappings. Missing manifests load as empty mappings. A malformed manifest raises an error. `read_manifest()` distinguishes a missing file from an empty mapping. The default cap is 8 MiB. `StaticUrls` expects relative filenames. Strict lookups fail on missing entries. With `strict: false` missing keys use their unversioned paths. A trusted custom URL function can also be supplied via `custom`. Templates apply their usual escaping to its result.

Briar generates filenames with a 16-character BLAKE3 prefix and keeps asset contents unchanged. This means CSS imports, images referenced within CSS, source maps, and JavaScript imports retain their original paths. Fingerprints identify changes to each file's own bytes. There is no dependency rewriting, MD5 name compatibility, remote backend, symlink mode, or recursive directory clearing.

## Development and verification

`settings.serve_debug(raw_path,if_none_match)` accepts a percent-encoded path without a query string or fragment. Only mount it on GET and HEAD routes in development. It defaults to a 404 and requires `debug: true` plus a local absolute URL prefix such as `/static/`. Each segment is decoded once. Do not pass an already decoded router value. The handler rejects hidden entries and returns conditional ETag responses. It performs filesystem reads for each request.

Run the native checks from `framework/` using the following command.

```bash
blood test --frozen --engine native --asan static_tests.blood static_{finders,collection,manifest}_tests.blood
```

After building `framework/polls`, run `python3 -B scripts/check_staticfiles.py` from the repository root on Linux. It generates an independent application, collects a real directory, loads the manifest, exercises template rendering, and verifies that symlinks and hard links cannot redirect collection.

## Object storage and publication modes

`StaticPublisher` supports a bounded in-memory `StaticObjectStore` as a
pathless destination. Use a dedicated store for public assets. With
`collectstatic --clear` this destination is rebuilt from the selected inputs.
The publisher retains the existing storage prefix and quota limits. Failed
writes and dry runs preserve the previous generation. A dry run skips writes
and cannot predict a quota error during a subsequent real collection.

The ordinary filesystem publisher rejects links and whole-tree clears. The permission-aware collector applies a local creation mask and explicit file modes without changing the process-wide umask.

## Managed development output

Use `ManagedStaticRoot.new(settings)?` for repeated collection into a new or empty local directory under exclusive control of one publisher. Retain the returned object and call `run(settings, ["collectstatic", "--link", "--clear"])?` with the desired flags. The managed collector requires the filesystem, randomness and libc services.

* `--link` publishes links to trusted local source files. Keep those sources available and under the same owner's control. Omitting this flag replaces links with copies.
* `--clear` removes stale leaf entries, including broken links. All files in the managed output are disposable. The collector leaves empty directories in place. It rejects intermediate links and hard-linked outputs and checks the destination's device and inode.
* `--dry-run` plans the changes without modifying the tree. A confirmation callback can cancel an actual clear or overwrite. Each replacement uses a rename. A failure during a later write can leave a mixture of generations.

The regular manifest and pruning options belong to the separate, ordinary collector. The development server's `bind_live` and `live_get` helper methods exercise finder-based serving on loopback with bounded UTF-8 test requests.
