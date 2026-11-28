# 04: Git version default through zerv

Status: resolved

Blocked by: 02

Spec: [bakelib restructure](../spec.md). Decided in: [Slim BaseSpace](../../bakelib-restructure/issues/02-slim-basespace.md).

**What to build:** `bake version` works in any git repo without a stack Space: `BaseSpace`'s default reads git through zerv with `_version_schema` instead of raising.

- [x] Default `_get_version` returns the zerv version from git; `_set_version` stays a no-op
- [x] Outside a git repo it still raises with a clear message
- [x] Works with no tags and in a shallow CI clone (tests with mocked zerv output for each case)
- [x] `PythonSpace` and `RustSpace` overrides keep winning (test a stack override)
- [x] Bakebook README and docs-site page describe the default

## Comments

- 2026-11-28: The default lives in `spaces/base/_versioning.py`. zerv itself fails with no reachable tag (also what a shallow clone without the tag gives), so on that error `_get_version` reruns zerv with `source="none"`, `tag_version="0.0.0"` and the distance, branch, commit hash and dirty state read from git. Outside a git repo it raises `RuntimeError` naming the class (no longer `NotImplementedError`). For ticket 05: this git read is the "no source" fallback; `_get_consistent_version(())` still raises `NotImplementedError`. Tests at the CLI seam are in `tests/unit/bakelib/spaces/base/test_versioning.py`; the glossary has a new `## Versioning` section (**Git version**) for **Version source** to join.
