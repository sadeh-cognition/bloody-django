# Running management code locally

`ManagementWorkspace.invoke` resolves project settings and command options against a compiled catalog. Register trusted initialization functions in `configuration.initializers` and `CommandModelModule` entries in `configuration.modules`. App labels are registered before nested model imports. Model requirements are checked after registration. An unregistered dependency, a missing model or a conflicting registration fails the command. This is a typed replacement for the import step. It cannot load arbitrary Python modules or discover commands from Python eggs.

When a command accepts `--database`, argument parsing validates the alias against the selected settings. A valid alias alone says nothing about connectivity or backend feature support.

## Starting an app or project

`StarterWorkspace` accepts standard templates and trusted custom templates. Use `StarterTemplate.from_tarball(path)` for a local file, `from_archive(bytes)` for an in-memory archive or `download(url)` with an explicit `http.Client` provider. The downloader sends the Briar and supported Django versions. Keep the default client restrictions for remote URLs. Only the local transport tests enable plain HTTP and loopback addresses.

* The archive reader accepts USTAR and gzip-compressed USTAR. Both the input and the expanded archive are limited to 16 MiB. It accepts at most 4,096 regular file and directory records. It rejects links, duplicate paths, unsafe paths and invalid checksums. Archive owner and permission metadata are ignored. It does not interpret extended tar headers.
* Only run this in a workspace controlled by the invoking user. Template files can become executable application code. The loader does not establish their authenticity. Review the source and verify its provenance independently.
* Unicode app labels keep their original spelling. For a generated config function that needs an ASCII identifier, the default template uses `App_` followed by the name's UTF-8 bytes in hexadecimal. Custom templates can use `{{ blood_app_identifier }}`.
* `create_masked` accepts an explicit POSIX creation mask for a standard scaffold. It applies modes to new entries without changing the process umask. A filesystem error can leave a partial scaffold.
* `create_formatted` runs the selected trusted executable with separate arguments after successful creation. A formatting failure is reported on stderr. It leaves the generated files in place.

## Executing a local shell command

`ManagementShell.run_local` compiles and executes a trusted Blood body in an isolated temporary package using `blood run --offline`. `ShellSource.command` takes precedence over UTF-8 input bytes supplied by the caller in `stdin`. Use `declarations` for file-scope definitions. Each source section is limited to 1 MiB. The compiler command has a 120 second timeout. The code sees `globals.version`, `globals.names` and `globals.tables`. Model names and table metadata are decoded from data files. They are never substituted into source. Live database handles and Python objects are unavailable in these globals.

**Never expose this API through a web endpoint, job queue or untrusted input.** The compiler and program inherit the account privileges and environment of the invoking process. Offline dependency resolution does not restrict filesystem access, network access or subprocesses. Use a trusted compiler and a local account with only the permissions you intend to grant.

Run the paired tests from `framework` with the pinned Blood toolchain and dependencies already fetched.

```sh
blood test --frozen --engine native management_modules_tests.blood management_script_tests.blood management_stream_tests.blood project_format_tests.blood project_archives_tests.blood
```
