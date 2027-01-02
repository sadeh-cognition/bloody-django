# Development file change monitoring

The optional [Blood monitor](../watchman/watchman.blood) uses the [Watchman CLI](../watchman/watchman_client.blood) and a private Unix socket. It polls project-relative clocks. A tick returns paths for a caller to handle. Integrate with a development supervisor if a changed file should restart an application. Persistent Python callbacks, automatic discovery of imported modules and service startup are outside this module.

Supply a trusted absolute executable, a socket owned by the application user and the project directory. Make sure the parent directories are trusted. Supply import locations explicitly through `search_path`. `DJANGO_WATCHMAN_TIMEOUT` selects a whole number of seconds from 1 to 3,600, default 5. The availability check has its own short deadline. Do not monitor an entire home directory. Use a disposable project for testing.

~~~blood
provide { std.sys.Host } {
    provide { WatchmanCli(move executable,move socket) } {
        WatchmanMonitor.check_availability()?
        let monitor = WatchmanMonitor.from_environment(project)?
        monitor.watch_dir(project,"*.blood")?
        monitor.update_watches(["package.lock"])?
        let changed = monitor.tick()?
    }
}
~~~

Add the two non-test Blood files to a separate copy of the core package. The application supplies the three paths, handles failures, polls for successive changes and owns service and watch cleanup. The CLI disables implicit daemon startup and client-side fallback.

## Reproduce the comparison

Run `python3 -B compatibility/watchman_ports.py --reports /tmp/briar-watchman-check` in a clean checkout with a new destination. Use Ubuntu 24.04 x86-64, Python 3.12, uv, Blood, apt package lists and dpkg-deb. To reuse verified local files, add `--archive /path/to/django-5.2.20.tar.gz --debs /path/to/packages`. The [fixture](../watchman/replay.py) checks package hashes and unpacks Watchman 4.9.0, libpcre3 and its Python binding without installation. A unique project marker confines the service to its temporary directory.

The replay selects the 13 Watchman-specific Django methods. It preserves injected failures and version responses in cases where Django mocks the client. A separate native regression creates and changes files, tests multiple globs, projected roots and clock advancement and checks for duplicate notifications. This additional regression earns no Django method credit. The runner checks which roots were watched and removes the private watch before stopping the daemon.
