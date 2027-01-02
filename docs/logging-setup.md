# Logging setup for project commands

`LoggingSetup.setup(mut settings)` resolves the project's `LazySettings` before invoking a handler factory. Factories receive the loaded settings and can call `logging_options()` without starting another configuration pass. Register trusted native constructors under dotted names using `factories.register`. To supply a custom `LOGGING_CONFIG`, register a named `LoggingConfigurator` in `configurators`.

The built-in dictionary reader accepts version 1 and a mapping of named handlers. It resolves their registered classes and applies optional log levels. A null `LOGGING_CONFIG` leaves the active configuration alone. The setup owns its handlers and callback state. They change only when every factory succeeds. Side effects outside that state remain the responsibility of the factory.

For `logging.config.fileConfig`, use a trusted regular UTF-8 file of up to 64 KiB. The supported INI shape is a single root logger with one `StreamHandler`, one `%(message)s` formatter, and literal `(sys.stdout,)` or `(sys.stderr,)` arguments. The reader supports DEBUG, INFO, WARNING and ERROR levels. Unknown directives fail explicitly. No expression evaluation or dynamic imports are performed.

Call `ManagementWorkspace.invoke_logged` with the command arguments and the matching settings module. The command runs after logging setup. The configured loggers retain normal Blood record limits. Call `LoggingSetup.drain` to append buffered stream records to the corresponding output of a `CommandResult`. Capture-only handlers retain records for the caller. This does not install a global logger.
