# 04: Library and service Space names

Type: grilling

Status: resolved

Blocked by: None

## Question

What are the library and service Spaces called, and how do they combine with language Spaces?

Proposal to grill: `BaseLibSpace` becomes `LibSpace`; `BaseServiceSpace` and `ServiceSpaceMixin` collapse into one `ServiceSpace`; `Base` is reserved for `BaseSpace`; `PythonLibSpace` and `RustLibSpace` stay as language-plus-library classes.

Evidence ([repo survey](../research/repo-survey.md)):

- zerv imports `BaseLibSpace` from `bakelib.space.lib`, which is not public, to publish one package to both PyPI and crates.
- A company Terraform Space uses `ServiceSpaceMixin` on bare `Bakebook`, and a company Docker Space defines `bd` with a different signature from bakelib's.
- No personal repo uses `BaseServiceSpace`.
- [Split GitHubActionsTools](03-split-github-actions.md) defined the kinds of reusable Bakebook: a Space is built on `BaseSpace`, and a capability any Bakebook can take is Utils. Because the company Terraform book takes `ServiceSpaceMixin` without `BaseSpace`, it was proposed as `ServiceUtils`, beside a service Space on `BaseSpace`; collapsing the two into one `ServiceSpace` would force `BaseSpace` on it.
- Multi-language repos exist (zerv: Rust plus Python; company infra repos: Terraform plus Python plus Node). When several language Spaces each define a version source, the first in the MRO wins and the repo overrides `_get_version`, as zerv does. Is that enough?

## Answer

Resolved in a grilling session (2026-11-28). The proposal changed: `Base` stays, with a sharper meaning.

- **The `Base` prefix** marks a class that does not work on its own: it gives structure (stubs, abstract methods, hooks) and the user must add something. It applies to every kind of reusable Bakebook, not only the root of a kind: `BaseSpace`, `BaseEnv`, `BaseLibSpace`, `BaseServiceUtils`, `BaseVersionedServiceSpace`. A class that does its job as is (`PythonSpace`) has no `Base`, even when others build on it.
- **`BaseLibSpace` keeps its name and becomes public** (exported from `bakelib`; zerv imports it from a private path today). Without `Base` it would read as complete, but its publisher is abstract. `PythonLibSpace` and `RustLibSpace` stay as the language-plus-library classes. No multi-registry class: zerv composes `RustSpace, PythonSpace, BaseLibSpace` and overrides `get_publisher`.
- **The service mixin splits by whether a version flows through `bd`.** `ServiceSpaceMixin` and `BaseServiceSpace` go, with no alias.

| Class                       | Built on                        | Owns                                                                                                                                                                         |
| --------------------------- | ------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `BaseServiceUtils`          | `Bakebook`                      | `service_name`; `build`, `deploy`, `assert-deploy`, `destroy` stubs; `bd()` runs build then deploy. For infra with no artifact (company Terraform).                          |
| `BaseVersionedServiceSpace` | `BaseServiceUtils`, `BaseSpace` | `build(version)`, `deploy(version)`, `bd(version)`: `bd` resolves the version once (zerv when not given) and passes it to both. For services that ship an artifact (Docker). |

It is a Space because resolving a version needs `BaseSpace`. `bd` only computes and passes the version, it does not write manifests; a Space whose artifact reads them (a wheel in an image) wraps its own `build` in `_version_bump_context`. No language-plus-service classes ship: deploy targets differ too much.

- **Version consistency by default.** Today the first version source in the MRO wins silently, and only zerv checks (`_get_consistent_version((RustSpace, PythonSpace))`). A cooperative hook `_get_version_sources()` (like `_get_mise_tools`) collects the readers: `PythonSpace` adds `pyproject.toml`, `RustSpace` adds `Cargo.toml`. `BaseSpace._get_version` requires all sources to agree and fails on a mismatch; git through zerv ([Slim BaseSpace](02-slim-basespace.md)) is the fallback only when there is no source, never a voter. zerv drops its override. Its own implementation slice.

Evidence: the company Docker book's `bd(version)` resolves once with `_determine_new_version` and passes the version to `build` and `deploy`; the company Terraform book takes the service commands on bare `Bakebook`, where a version means nothing.
