# 07: Orchestrator Space: what it is and where it goes

Type: grilling

Status: open

Blocked by: None

## Question

A multi-project orchestrator runs commands across several child `bakefile.py` files in one repo. It won't ship soon, but what is it, and where in the layout does it go?

Evidence: a company monorepo's root book adds `*c` variants of setup-dev, update, build-and-deploy, lint, test and assert-setup-dev. They run about 10 child bakefiles through `ParallelCliTaskRunner`/`SequentialCliTaskRunner`, set an environment variable per child and filter by glob ([repo survey](../research/repo-survey.md)). Company infra repos also have child bakefiles per layer.

To decide: is it a Space or something in `bake` core (ADR 0005 says one bakefile per run, no merging); its name ("orchestrator" already names the factory component that starts runs, so pick a term that does not clash); and how it differs from `EnvBakebooks`. Since [Split GitHubActionsTools](03-split-github-actions.md), "Space" means a Bakebook built on `BaseSpace`; anything else is Utils, Vars, an Env Bakebook or a plain `...Bakebook`.

## Comments

- 2026-11-28: from [Library and service Space names](04-role-space-names.md): the orchestrator runs plain `bake bd` in each child and passes no version; each child resolves its own.
