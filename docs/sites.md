# Publication sites

The optional site directory uses the same `publication_site` model as [published pages and feeds](publication.md). A `SiteRecord` holds a positive ID, a domain (optionally with a port) and a display name. Its natural key is the domain.

## Installation and defaults

Include `briar.publication_site_model()` in the application's migrations. For a fresh, empty development database the following code creates the table and fills the first example entry.

```
let model = briar.publication_site_model()
model.create(mut db)?
let sites = briar.SiteDirectory.new(.Some(1),["example.com"])
let message = sites.create_default(mut db)?
```

`create_default` issues one conditional insert. The returned message is empty when there was no change or verbosity is disabled. Print it in a management command if needed. The default ID is 1 when no fixed site is configured. To limit initialization by database alias, pass a trusted `fn(str) -> bool` as the final argument to `sites.create_default(mut db, false, .Some(allow_migrate))?`. Each directory belongs to a single database. To enable post-migration initialization, register the receiver once and use the signal-aware migration entry point.

```blood
let hooks = briar.PostMigrate {}
let connected = hooks.connect_sites()
let messages = hooks.migrate(mut db,history,target,mut sites)?
```

The `sites` sender runs after a successful migration, including an unchanged target. The receiver checks for the site table and honors `hooks.allow_migrate`, the configured site ID and directory alias. A receiver failure stops site initialization. Already committed schema changes remain in place. Calling `hooks.send(mut db,mut sites,"sites",0)?` separately runs the same receivers without a creation message. Plain `db_migrate` has no implicit receivers.

Replace the example domain before enabling the site. `sites.save(mut db, record)?` creates a site when its ID is zero and updates an existing site otherwise. The returned record includes its primary key. Domain names are stored in lowercase with the DNS root dot removed. Use ASCII or punycode host names. An explicit port is significant. The database enforces uniqueness of canonical entries. Admin or raw SQL writes bypass the directory's normalization, validation and invalidation.

## Selecting a site

```
let sites = briar.SiteDirectory.new(.None,["example.com","news.example.com"])
let source = briar.RequestAuthority { host: request.header("Host"), secure: request.secure }
let record = sites.get_current(mut db,source)?
let publication = record.publication()?
```

In host-based mode, validation against the allowlist happens before every lookup, including cache hits. An exact host and port match takes precedence over the domain alone. Unknown sites raise `SiteError.Missing`. Use `.Some(id)` for a fixed site independent of the request. Continue validating the incoming Host at the gateway in either mode. `check_site_id` checks a JSON settings value before conversion and reports `sites.E101` for a non-integer, non-null value.

`sites.resolve(mut db, source)?` produces `.Stored(record)` when the sites app is installed. With `sites.installed = false` it returns `.Request(site)` instead, using the original validated authority as both domain and name. This request-derived value is read-only. `sites.middleware(mut db, request, handler)?` supplies a `SiteRequest` to a pure response handler without changing the gateway or the original request type.

## Cache lifetime

Reads are uncached by default. For repeated lookups on one connection use `SiteDirectory.new(.None, hosts, 32)` to keep at most 32 entries. A save or deletion through that directory invalidates all its keys for the record. After other writes, a rollback, or configuration changes, call `clear_cache()` or create a fresh directory. `invalidate(id, alias)` ignores notifications for other databases. No invalidation is broadcast across processes. Leave caching disabled for independently writable site tables.

The tests cover two SQLite databases with explicit aliases. They do not establish sequence handling on PostgreSQL or Oracle.
