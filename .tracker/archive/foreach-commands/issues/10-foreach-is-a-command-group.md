# 10: `bake foreach` is a command group

Spec: [foreach commands](../spec.md) (Revision 2). Glossary: **Foreach command**.

**What to build:** `bake foreach` becomes a typer command group and each declared foreach command becomes one of its subcommands, so typer draws the help and each command has its own `--help`. Foreach's own flags (`--include`, `--exclude`, `-c/--concurrency`, `--fail-fast/--no-fail-fast`, `-v`) are options of the group and go before the command name. A foreach command passes everything after its name to the SubBakebooks, replacing its default arguments whole, as today. `ForeachCommand` gains an optional `help`. The current epilog, the usage-line override and the per-bakebook help command class go. Build the subcommands per MetaBakebook from its `foreach_commands` table on bake's existing command group registration.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] `bake foreach -c 1 -v update` runs `update` with its default arguments in each SubBakebook, one at a time, with passing output shown; the runner settings and child command lines match what the old `bake foreach` produced.
- [x] Everything after a foreach command's name, unknown options included, reaches the SubBakebooks and replaces the default arguments whole.
- [x] `bake foreach <command> --help` shows the command's help, default arguments, concurrency (when set), SubBakebooks and whether it is verbose, and states that typed arguments replace the defaults; `bake foreach <command> -- --help` passes `--help` to the child.
- [x] An undeclared command exits 2 before any process starts, with an error that lists the declared foreach commands; `_foreach` called directly keeps its exit 1 error.
- [x] `bake foreach --help` lists the foreach commands in typer's own Commands panel, each row showing its `help` when given, else a summary (default argument line, SubBakebooks when not all, `verbose`); a SubBakebooks panel in typer's style lists the resolved paths, with a plain-text form when rich or markup is off.
- [x] An empty table shows "none declared" in the group help; a SubBakebook entry matching no bakefile does not fail the help.
- [x] `bake foreach` with no command shows the group help.
- [x] `_foreach(args, ...)` keeps its signature and rules; `bake -n foreach ...` still passes the dry run to each child.
- [x] The demo foreach scenes use the group form and `bake demo all` ends with every scene passing or failing as meant (`foreach-undeclared` now exits 2).
- [x] The MetaBakebook docs show the new help and exit code, the step-model release notes say an undeclared command is a usage error, and the glossary entry for **Foreach command** says it is a subcommand of `bake foreach` and drops "sub-command" from _Avoid_.
- [x] The meta CLI tests are rewritten for the group form; targeted tests and `bake lint` pass.

## Comments

- The group's flags reach the foreach command through click's shared `ctx.meta`, set by the group callback. Each subcommand is built by `MetaBakebook._foreach_command(name)`, the place ticket 11 extends for a function `args`.
- The SubBakebooks panel needs the bakebook's paths at help time, so the group class is a small per-bakebook subclass of a shared `_ForeachGroup` that holds only the path function. The rich panel and the rich/plain check live in `bake._typer_compat` (`print_help_panel`, `uses_rich_help`), next to typer's other private imports.
- The plain-text help shows only without rich installed: a bakebook's own typer apps use typer's default markup mode, not bake's colour-off setting.
- The demo scenes run their `$ ...` line through the real `foreach` group (`MetaDemoBakebook._bake_foreach`).
