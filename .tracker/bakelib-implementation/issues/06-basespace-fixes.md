# 06: BaseSpace fixes: exclusion and assert-setup-dev

Status: ready-for-agent

Blocked by: 02

Spec: [bakelib restructure](../spec.md). Decided in: [Slim BaseSpace](../../bakelib-restructure/issues/02-slim-basespace.md).

**What to build:** a repo without tests declares it once by exclusion, a typo in an exclude list fails loudly, and `assert-setup-dev` fails when a tool is missing.

- [ ] An `__exclude_command_methods__` entry that matches no method fails at load, naming the entry
- [ ] `assert-setup-dev` skips its test step when `test` is excluded; a repo excluding `test`, `test_all`, `test_integration` needs no stub and passes
- [ ] `_assert_tools` reports every missing tool, then exits non-zero; a tool in an unexpected location stays a warning
- [ ] Tests at the CLI seam for each case
- [ ] bakefile's own `bakefile.py` and examples still load; bakebook README updated
