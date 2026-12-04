---
status: superseded by ADR-0015; it superseded the toggle in the "Ownership and rollout" section of ADR-0006
---

# Managed content is a Space listed in the class line

ADR 0006 put managed content in `BaseSpace` behind a `bake_manage_content` field (or `BAKE_MANAGE_CONTENT=true`), off by default during the beta. With it off, `bake --help` still listed `bake mc lock` and `bake mc sync`, which could only fail, every Space still carried the gitignore and pre-commit methods, and a Space whose only job is writing files (the zerv flow Space) silently wrote nothing. The environment variable also let CI and a laptop disagree on whether a repo had managed content.

Managed content is now its own Space, `ManagedContentSpace`, built on `BaseSpace` and named without `Base` because it works on its own (ADR 0010). It holds the `mc` group, assembling and syncing managed content, `BaseSpace`'s former three managed files (`.gitignore`, `oxfmt.config.ts`, `.pre-commit-config.yaml`) and the methods that only feed them (`_get_managed_files()`, `_get_managed_values()`, `_get_gitignore_upstream()`, `_get_pre_commit_hooks()`). A project turns it on by listing it in its bakebook's bases, so `bakefile.py` shows it in review and no setting can differ between machines. It is off unless listed, permanently, not as a beta default.

A Space that declares managed files or pre-commit hooks builds on `ManagedContentSpace`: `GitHubActionsSpace` (so the security and zerv flow Spaces), `RenovateSpace` and `DvcSpace` (it adds a pre-commit hook). Listing one of them turns managed content on, so a Space cannot silently write nothing. A type checker catches only part of the mistake of declaring them without building on `ManagedContentSpace`: an override that calls `super()._get_managed_files()` or `super()._get_pre_commit_hooks()` fails the check, since `BaseSpace` does not have them, but one that returns its own dict without `super()` passes and is never read. Because Python orders a base after any class built on it, a project lists `ManagedContentSpace` after those Spaces.

Stack Spaces stay off it, so managed content is strictly opt-in for a Python, Rust or Node repo. A stack Space describes its `.gitignore` through two stack hooks on `BaseSpace`, `_get_gitignore_templates()` and `_get_gitignore_lines()`, which return empty sets there and which `RustSpace` and `BaseNodeSpace` extend with `super()`, like the install and CI cache methods. `ManagedContentSpace` extends them with the shared templates and lines and is the only reader, so they cost nothing without it, and the result is the same in any base order.

Bare `BaseSpace` still runs `oxfmt` in lint and `pre-commit install` in setup-dev; without `ManagedContentSpace` the repo owns those config files. `ManagedContentSpace` adds its drift check, sync, lock and refresh as named steps at a checkpoint (`managed-content-drift` at lint's `pre-format`, `managed-content-sync` at setup-dev's `pre`, `managed-content-lock` and `managed-content-refresh` at update's `pre` and `post`, ADR 0013), so they run at the same moment wherever it sits in the bases.

For the release that removes the field, a bakebook built on `BaseSpace` that still defines `bake_manage_content` fails at load, telling the project to list `ManagedContentSpace`; otherwise pydantic would ignore it and managed content would silently stop. `BAKE_MANAGE_CONTENT` is no longer read.

## Considered Options

- **Keep the field, default it on.** Rejected: a repo that does not want managed content would still carry the gitignore and pre-commit methods and have to opt out, and the environment variable keeps CI and local runs able to differ.
- **One class per managed file** (gitignore, oxfmt config, pre-commit config). Rejected: a project that wants only some of them detaches the others with `.detach()`, which ADR 0006 already provides, and per-file classes multiply the bases in every class line.
- **Stack Spaces build on `ManagedContentSpace`** because `RustSpace` and the Node Spaces extend the gitignore methods, so `BaseSpace` keeps none of them. Rejected: every Rust or Node repo would get managed content without listing it, against keeping it opt-in. The cost of the chosen option is two empty methods on `BaseSpace`, and a type checker does not flag a Space that extends only them without `ManagedContentSpace`, which is harmless since nothing reads them then.
