# 05: Version sources must agree

Status: ready-for-agent

Blocked by: 04

Spec: [bakelib restructure](../spec.md). Decided in: [Library and service Space names](../../bakelib-restructure/issues/04-role-space-names.md).

**What to build:** in a multi-language repo, every declared version source is read and they must agree, instead of the first in the MRO winning silently.

- [ ] Cooperative hook `_get_version_sources()` on `BaseSpace` (like `_get_mise_tools`); `PythonSpace` adds `pyproject.toml`, `RustSpace` adds `Cargo.toml`
- [ ] `BaseSpace._get_version` reads all sources and fails on a mismatch, naming each source and its value
- [ ] Git through zerv (ticket 04) is used only when there is no source, never as a voter
- [ ] Composing `RustSpace`, `PythonSpace` and `BaseLibSpace` gives the agreed version with no override (zerv can then drop its own; that downstream change is not part of this ticket)
- [ ] Tests at the CLI seam: one source, two agreeing, two disagreeing, none (git fallback), in both base orders
- [ ] Bakebook README documents the hook
