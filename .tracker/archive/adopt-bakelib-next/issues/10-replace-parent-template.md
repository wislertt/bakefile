# 10: Replace a parent template with from_text

**What to build:** A project stages a template fix by replacing a Space's template with its own text, with no adapter subclass or private imports; a replaced zerv flow `ci.yml` or `cd.yml` still gets the flow's sections (spec: Replacing a template, user stories 4, 5).

**Blocked by:** 01, 09

**Status:** resolved

- [x] The zerv flow Space inserts its sections where content is assembled, after `_get_managed_files()`
- [x] A bakebook that replaces the `ci.yml` entry with `ManagedFile.from_text(...)` renders its own text plus the sections, and is not rejected as already managed
- [x] The same works for `cd.yml` and for a base-Space template
- [x] A test reproduces zerv's staging case without private names
- [x] The managed-content docs show how to replace a parent template

## Comments

- Sections are inserted in a new `ManagedContentSpace._assembled_managed_files()` (default: `_get_managed_files()`), which `_managed_content()` and `TemplateSuite` read; `ZervFlowGitHubActionsSpace` overrides it. Detached or removed `ci.yml`/`cd.yml` entries get no sections; a replaced template without the `zerv_flow_sections` hook fails with a message naming the file.
- zerv's staging case is `TestReplacingATemplate` in `tests/unit/bakelib/spaces/github_actions/test_zerv_flow.py` (a staged fixed-text fix on both workflows, pins and edited blocks carried across swapping in and out). The base-Space case replaces `oxfmt.config.ts`.
- `PreviousLayout` (test fixture) now keeps the hook, since sections are no longer in the text it reads.
