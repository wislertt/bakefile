# 06: BaseSpace fixes: exclusion and assert-setup-dev

Status: resolved

Blocked by: 02

Spec: [bakelib restructure](../spec.md). Decided in: [Slim BaseSpace](../../bakelib-restructure/issues/02-slim-basespace.md).

**What to build:** a repo without tests declares it once by exclusion, a typo in an exclude list fails loudly, and `assert-setup-dev` fails when a tool is missing.

- [x] An `__exclude_command_methods__` entry that matches no method fails at load, naming the entry
- [x] `assert-setup-dev` skips its test step when `test` is excluded; a repo excluding `test`, `test_all`, `test_integration` needs no stub and passes
- [x] `_assert_tools` reports every missing tool, then exits non-zero; a tool in an unexpected location stays a warning
- [x] Tests at the CLI seam for each case
- [x] bakefile's own `bakefile.py` and examples still load; bakebook README updated

## Comments

- 2026-11-28: The exclude check lives in bake core (`Bakebook._register_marked_methods`), so it applies to every Bakebook, not only Spaces. An entry must name a command method (an undecorated helper fails too). It raises `BakebookError`, which `bake` prints as one line. Downstream repos that list command names (xbrain's `test-all`, `test-integration`) or removed methods fail to load until they fix the list.
- 2026-11-28: `_assert_which_path` now returns `True` for a tool in an unexpected location (warning only) and `False` only when the tool is missing. `_assert_tools` collects the missing tools and raises `typer.Exit(1)`.
