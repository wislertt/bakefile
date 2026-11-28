# 05: Version sources must agree

Status: resolved

Blocked by: 04

Spec: [bakelib restructure](../spec.md). Decided in: [Library and service Space names](../../bakelib-restructure/issues/04-role-space-names.md).

**What to build:** in a multi-language repo, every declared version source is read and they must agree, instead of the first in the MRO winning silently.

- [x] Cooperative hook `_get_version_sources()` on `BaseSpace` (like `_get_mise_tools`); `PythonSpace` adds `pyproject.toml`, `RustSpace` adds `Cargo.toml`
- [x] `BaseSpace._get_version` reads all sources and fails on a mismatch, naming each source and its value
- [x] Git through zerv (ticket 04) is used only when there is no source, never as a voter
- [x] Composing `RustSpace`, `PythonSpace` and `BaseLibSpace` gives the agreed version with no override (zerv can then drop its own; that downstream change is not part of this ticket)
- [x] Tests at the CLI seam: one source, two agreeing, two disagreeing, none (git fallback), in both base orders
- [x] Bakebook README documents the hook

## Comments

- 2026-11-28: `_get_version_sources()` returns `dict[str, Callable[[], str]]` (source name to reader). Each Space puts its own entry before `**super()._get_version_sources()`, so the first base in the MRO leads and its raw value (format) is what `bake version` prints. `PythonSpace` and `RustSpace` no longer override `_get_version`; the git read is `_get_git_version()`. `_get_consistent_version` stays (zerv still calls it) and shares the mismatch check; it can go once zerv drops its override. Glossary gains **Version source**; docs site Version section shows the hook.
- 2026-11-28: `Bakebook._register_marked_methods` `getattr`s every attribute at construction, so the `_version` property (and zerv, for a Space with no source) is read whenever a Space is built. This broke two `TestBd` tests on the integration tip (from tickets 03 and 04 together); fixed test-only by giving the test `DockerSpace` a version source. Worth fixing in bake core (skip properties) separately.
