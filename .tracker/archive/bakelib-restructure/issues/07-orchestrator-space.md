# 07: Orchestrator Space: what it is and where it goes

Type: grilling

Status: resolved

Blocked by: None

## Question

A multi-project orchestrator runs commands across several child `bakefile.py` files in one repo. It won't ship soon, but what is it, and where in the layout does it go?

Evidence: a company monorepo's root book adds `*c` variants of setup-dev, update, build-and-deploy, lint, test and assert-setup-dev. They run about 10 child bakefiles through `ParallelCliTaskRunner`/`SequentialCliTaskRunner`, set an environment variable per child and filter by glob ([repo survey](../research/repo-survey.md)). Company infra repos also have child bakefiles per layer.

To decide: is it a Space or something in `bake` core (ADR 0005 says one bakefile per run, no merging); its name ("orchestrator" already names the factory component that starts runs, so pick a term that does not clash); and how it differs from `EnvBakebooks`. Since [Split GitHubActionsTools](03-split-github-actions.md), "Space" means a Bakebook built on `BaseSpace`; anything else is Utils, Vars, an Env Bakebook or a plain `...Bakebook`.

## Comments

- 2026-11-28: from [Library and service Space names](04-role-space-names.md): the orchestrator runs plain `bake bd` in each child and passes no version; each child resolves its own.

## Answer

A **`MetaBakebook`** in bakelib: a Bakebook that runs commands in the Bakebooks of the `bakefile.py` files it declares below it, each in its own `bake` process. Its children are just Bakebooks; it never imports them, and a child can itself be a MetaBakebook.

- **Home**: bakelib, not bake core. [ADR 0005](../../../../docs/adr/0005-one-bakefile-per-run-no-merging.md) stands unchanged: each child is its own run of `bake`, built on the existing `CliTaskRunner`s in `bake.ui.run`.
- **Name**: `MetaBakebook`, after the `meta` multi-repo tool. "Orchestrator" stays the factory's word. Rejected: Workspace ("Space" comes from it), Monorepo (names the repo, not the Bakebook), Umbrella, Fleet, Bookshelf (a container, not a book), Atlas, Omnibus, Collection (`CollectionUtils` reads as list helpers and fits `EnvBakebooks` equally well).
- **Kind**: a Utils by behaviour (one capability, used alone as `bakebook = MetaBakebook(...)` or mixed into a root Space), named as a recorded exception in [ADR 0010](../../../../docs/adr/0010-four-kinds-of-reusable-bakebook.md): here "Bakebook" names what it manages, not its kind.
- **Command**: one forwarding command, `bake foreach [loop flags] <command> [args]`, instead of `*c` twins (run-abc's `lintc` and the like). Loop flags end at the first plain word, so no `--`. Flags: `--include`/`--exclude` (repeatable globs on child paths), `-j N`, `--keep-going`; everything after the command goes to the child. Only a verb-style loop (yarn `workspaces foreach`, `meta exec`, `git submodule foreach`) works without core changes; flag-on-command (`pnpm -r`) and addresses (`mise //path:task`) need parsing in core.
- **Children are declared**, not discovered: a list of paths, globs allowed, each with optional environment variables.
- **Independent of `EnvBakebooks`**: the MetaBakebook passes per-child environment variables (`ENV=dev`); the child's own `EnvBakebooks` resolves them. `EnvBakebooks` picks one Bakebook inside one file; a MetaBakebook spans files.
- **A missing command** fails that child like any other failure; no skip flag in v1.
- **Parallel by default**; `-j 1` runs one at a time, and a subclass can set its own default.
- **Terraform**: the future Terraform Space declares its layers as children of a MetaBakebook (with `-j 1` where order matters) instead of carrying its own runner, replacing the company `TerraformMonoSpace` pattern.

**Glossary:** **MetaBakebook** added to `GLOSSARY.md`. **ADR:** exception line added to ADR 0010.
