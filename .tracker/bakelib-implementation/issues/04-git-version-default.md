# 04: Git version default through zerv

Status: ready-for-agent

Blocked by: 02

Spec: [bakelib restructure](../spec.md). Decided in: [Slim BaseSpace](../../bakelib-restructure/issues/02-slim-basespace.md).

**What to build:** `bake version` works in any git repo without a stack Space: `BaseSpace`'s default reads git through zerv with `_version_schema` instead of raising.

- [ ] Default `_get_version` returns the zerv version from git; `_set_version` stays a no-op
- [ ] Outside a git repo it still raises with a clear message
- [ ] Works with no tags and in a shallow CI clone (tests with mocked zerv output for each case)
- [ ] `PythonSpace` and `RustSpace` overrides keep winning (test a stack override)
- [ ] Bakebook README and docs-site page describe the default
