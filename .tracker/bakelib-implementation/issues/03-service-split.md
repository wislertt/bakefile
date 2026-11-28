# 03: Service split: BaseServiceUtils and BaseVersionedServiceSpace

Status: ready-for-agent

Blocked by: 02

Spec: [bakelib restructure](../spec.md). Decided in: [Library and service Space names](../../bakelib-restructure/issues/04-role-space-names.md).

**What to build:** infra with no artifact takes service commands on a bare `Bakebook`, and a service with a versioned artifact gets one version resolved once and passed to both build and deploy. `ServiceSpaceMixin` and `BaseServiceSpace` go, with no alias.

- [ ] `BaseServiceUtils` (on `Bakebook`, in `bakebooks/misc`): `service_name`; `build`, `deploy`, `assert-deploy`, `destroy` stubs; `bd` runs build then deploy
- [ ] `BaseVersionedServiceSpace` (on `BaseServiceUtils` and `BaseSpace`, in `spaces/misc`): `build(version)`, `deploy(version)`, `bd(version)`; `bd` resolves the version once (zerv when not given) and passes the same value to both
- [ ] `bd` writes no manifests; the bakebook README notes that a Space whose artifact reads manifests wraps its own `build` in the version bump context
- [ ] Tests at the CLI seam: `bd` with and without a version, version resolved exactly once, build failure stops deploy
- [ ] Both exported from `bakelib`; old names gone; glossary and docs updated
