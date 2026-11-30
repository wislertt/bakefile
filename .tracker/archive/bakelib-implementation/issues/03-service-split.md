# 03: Service split: BaseServiceUtils and BaseVersionedServiceSpace

Status: resolved

Blocked by: 02

Spec: [bakelib restructure](../spec.md). Decided in: [Library and service Space names](../../bakelib-restructure/issues/04-role-space-names.md).

**What to build:** infra with no artifact takes service commands on a bare `Bakebook`, and a service with a versioned artifact gets one version resolved once and passed to both build and deploy. `ServiceSpaceMixin` and `BaseServiceSpace` go, with no alias.

- [x] `BaseServiceUtils` (on `Bakebook`, in `bakebooks/misc`): `service_name`; `build`, `deploy`, `assert-deploy`, `destroy` stubs; `bd` runs build then deploy
- [x] `BaseVersionedServiceSpace` (on `BaseServiceUtils` and `BaseSpace`, in `spaces/misc`): `build(version)`, `deploy(version)`, `bd(version)`; `bd` resolves the version once (zerv when not given) and passes the same value to both
- [x] `bd` writes no manifests; the bakebook README notes that a Space whose artifact reads manifests wraps its own `build` in the version bump context
- [x] Tests at the CLI seam: `bd` with and without a version, version resolved exactly once, build failure stops deploy
- [x] Both exported from `bakelib`; old names gone; glossary and docs updated

## Comments

- 2026-11-28: Module homes: `BaseServiceUtils` in `bakebooks/misc/service.py`, `BaseVersionedServiceSpace` in `spaces/misc/service.py`. `BaseServiceUtils` keeps a private copy of the "not available" stub helper because `spaces/base/_core` imports `bakebooks/misc`, so importing back would be circular.
- 2026-11-28: `build`, `deploy` and `bd` on `BaseVersionedServiceSpace` take `--version` as an option (`params.BuildVersionOption`, `params.DeployVersionOption`, `params.BdVersionOption`, the first and last new). `bd` resolves through `_determine_new_version` (zerv `flow` when no version is given).
- 2026-11-28 (review fix): `bd` without a version failed in a repo with no reachable tag (new repo, shallow clone), unlike `version`. `_determine_new_version` now resolves through `_git_flow`, the same no-tag fallback (count from 0.0.0) `_get_git_version` uses, so `bd`, and the lib `publish` bump that shares `_determine_new_version`, get it too. CLI test with zerv mocked in `tests/unit/bakelib/spaces/misc/test_service.py`.
