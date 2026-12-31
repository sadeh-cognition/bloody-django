# Application management commands

A `CommandRegistry` collects application-defined commands. It supports calls from Blood, captured command-line execution and a process entry point. Registration is explicit. The existing Polls CLI continues to work independently.

## Register and run a command

```blood
priv fn welcome(mut ctx: CommandContext) -> CommandReply {
    let title = ctx.args.text("title")
    .Output("Welcome, $title ${ctx.label}!")
}

priv fn tools() -> CommandRegistry fails { CommandError } {
    let reg = CommandRegistry.new("1.0")
    let greet = ManagementCommand {
        name: "greet", description: "Welcome one or more people.",
        positionals: .Labels, handle: welcome,
        options: [CommandOption { name: "title", short: "t", initial: .Text("Dr") }],
    }
    reg.install(CommandApp { name: "example.books", label: "books", commands: [move greet] })?
    reg
}
```

`tools()?.call("greet",["Ada","Lin"],[("title",.Text("Prof"))])?` returns a `CommandResult`. Its `stdout` contains a greeting for each name, in order. `value` holds the joined return text. A command can also write directly to `ctx.result` and return `.Done`. `ctx.result.write("Invalid input",true,"ERROR")` writes a styled line to the error stream when color is enabled. A callback can return `.Failed("Message",3)` to signal a command error. Keep secrets out of arguments and messages.

* `call` and `call_typed` propagate `CommandError`. Typed positional numbers and integer lists are converted to words without invoking a shell. Named values retain their types.
* `run_from_argv(["books","greet","-t","Dr","Ada"])` takes a program name followed by arguments. It captures status, stdout and stderr. Argument errors return 2. Handler errors return the specified nonzero code.
* `execute("books")?` reads `std.sys.Env`, writes the captured streams to `std.sys.Stdio` and returns the exit code. Supply these services from the host or a test layer.
* `help` groups commands by application, `help --commands` lists command names and `help greet` shows command usage. Set `hidden` to option flags or scalar positional names to suppress help entries. Their defaults still apply.

Install applications in priority order. The first application declaring a command wins. Duplicate application labels or repeated commands within one registration fail validation. `.Applications` resolves every requested app label before invoking any callback. `ctx.application` holds its registered full name. `.Labels` calls the handler once per label. `.Many` passes all labels together through `ctx.args.labels`. The default `.None` rejects positional arguments.

## Options, subcommands and checks

Use a long name without dashes at the start and an optional one-character `short`. Both `--foo-bar=value` and `--foo-bar value` populate `foo_bar` unless `dest` overrides it. Use `--` to end option parsing. Choose `.Text`, `.Integer`, `.Integers`, `.StoreTrue`, `.StoreFalse`, `.Count`, `.Constant(n)` or `.AppendConstant(n)`. `choices` restricts values. Set `required` for an individual option. An identical nonempty `group` makes options mutually exclusive. Include the group in `required_groups` to require one selection.

Use `branches` for subcommands. A `CommandBranch` declares a path such as `["catalog","import"]`, leaf options and positional arguments. Write the path immediately after the command name, before options. The selected path is available in `ctx.args.subcommands`. Optional `branch_keys` expose each component as a named argument. Branches must be unambiguous. Subcommand names must be passed positionally.

Register `reg.check` to run system checks. Command-line execution runs the hook by default. Programmatic calls skip it unless `("skip_checks",.Boolean(false))` is supplied. Disable checks for a command using `system_checks: false` or restrict them with `check_tags`. A command setting `check_migrations: true` also requires a `reg.migration_check` callback. The registry does not infer a database connection or discover checks automatically.

`CommandProfiles` selects a pre-registered registry using `--settings` before looking up the command. No Python modules are imported. `--pythonpath` and `--traceback` are exposed as argument values only. This API has no interactive prompts, streaming output, Python package discovery or general argparse compatibility.

## Database-backed commands

For handlers that need database access or other Blood services, declare `handle: external_command` and drive a plan from an application runner. Calling such a placeholder directly fails. The following assumes an `enqueue` command with `.Labels` and an existing `task(label)` table.

```blood
let plan = registry.prepare("enqueue",["first","second"])?
while plan.pending() {
    let item = plan.context.label.clone()
    let _ = db_exec(mut db,"INSERT INTO task VALUES (?)",[item.clone()])?
    plan.reply(.Output("queued $item"))?
}
let result = CommandPlan.finish(move plan)?
```

`prepare` performs argument, application and configured preflight checks before returning. Set its last parameter to `true` to use CLI check defaults. Each reply advances the plan. Unfinished and failed plans cannot report success. The application owns connections and transactions. `output_transaction` wraps returned SQL text in `BEGIN;` and `COMMIT;` for display only. Use database transaction APIs for atomic writes.

Run `blood test --frozen --engine native management_admin_tests.blood management_user_tests.blood` from `framework/`. The Django-derived tests use fixture commands. A name in their help output does not install that Django command in an application.

