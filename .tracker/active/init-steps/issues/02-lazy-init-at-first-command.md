# 02: `lazy_init` runs at the first command, once

Status: ready-for-agent

**What to build:** `lazy_init` becomes lazy in the glossary's sense: deferred until needed and run once. Bakebook construction and `get_bakebook()` no longer run it. Under the `bake` CLI it runs just before the first command body of that bakebook runs; `--help`, tab completion and command listing never run it. From Python without the CLI, the caller runs `lazy_init()` explicitly. A per-instance guard makes a second call, a nested command or a later command do nothing; a raising `lazy_init` leaves the guard unset. `_auto_lazy_init` and the `lazy_init` argument of `get_bakebook()` and its EnvBakebooks wrapper are removed (breaking). See the spec's When `lazy_init` runs, Run once and Removed decisions.

**Blocked by:** None (can start immediately)

- [ ] Constructing a bakebook, or selecting one with `get_bakebook()`, does not run `lazy_init`
- [ ] A real `bake <command>` run runs `lazy_init` once, before the command body
- [ ] A command that calls another command still runs `lazy_init` once
- [ ] `bake --help`, a command's `--help`, tab completion and command listing do not run `lazy_init`
- [ ] With EnvBakebooks, only the selected env runs `lazy_init`
- [ ] Calling `lazy_init()` twice runs it once; if it raised, the next call runs it again
- [ ] An existing `lazy_init()` override still runs, now deferred and once
- [ ] `_auto_lazy_init` and `get_bakebook(lazy_init=)` are gone, with their tests rewritten for the new behaviour
- [ ] Logging still works for a command: `lazy_init` still calls `setup_logging()` (ticket 03 changes how)
- [ ] Glossary gains **Lazy**: deferred until needed and run once
- [ ] ADR: `lazy_init` runs at the first command instead of at load, and why
- [ ] Bakebook README describes when `lazy_init` runs
