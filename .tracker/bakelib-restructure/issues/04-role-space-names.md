# 04: Library and service Space names

Type: grilling

Status: open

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
