# 03: Logging in two guarded roles, `bootstrap_logging` and `lazy_setup_logging`

Status: resolved

**What to build:** logging set-up has two entry points, each guarded in code, replacing `setup_logging_when_needed` and the settings flag that guards it today. `bootstrap_logging` is the CLI's set-up before any bakefile loads, armed once per process. `lazy_setup_logging` is the bakebook's set-up, run once per process from `lazy_init` through the bakebook's `setup_logging()` method, so overrides (a custom JSON sink) apply under `bake`; it replaces the bootstrap. The CLI no longer runs its own set-up after the bakefile loads. Both keep today's deferral to the first record or the first Loguru import. See the spec's Logging, two roles decision.

**Blocked by:** 02 (`lazy_init` must run at the first command before it can own post-load logging)

- [x] First, a failing test shows today's bug: a bakebook's `setup_logging()` override (a custom sink) is not used for a command's logs under `bake`
- [x] After the change, that override is used for the command's logs
- [x] An error while loading a broken bakefile is still logged through the bootstrap
- [x] A `bakefile` CLI command and a missing bakefile still log through the bootstrap
- [x] `--bake-log` and verbosity options still win over the bakebook's fields
- [x] A second `bootstrap_logging` does nothing
- [x] A second `lazy_setup_logging` with the same settings does nothing; with different settings it raises, naming both
- [x] A run that logs nothing still does not import Loguru
- [x] Tests have a private way to reset both guards; it is not public API
- [x] Logger README (logging lifecycle) and the logging usage page describe the new order
