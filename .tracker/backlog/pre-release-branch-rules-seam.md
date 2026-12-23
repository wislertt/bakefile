# One setting for the pre-release branch rules

Status: needs-triage

Raised by the 2026-12-15 retro.

## Problem

In `ZERV_CI_VERSIONING` (`src/bakelib/spaces/github_actions/zerv_flow_jobs/ci-versioning.yml`), `check-pre-release` hard-codes `branch_prefixes: ["release/", "beta/"]` and `branch_names: ["develop"]`, and `zerv-versioning` passes no `branch_rules`. The two agree only because the lists match zerv's `default_rules()` (wislertt/zerv `rust/src/cli/flow/branch_rules.rs`: `develop`, `beta/*`, `release/*`).

A repo can change zerv's rules without bake: the `branch_rules` input of zerv's `shared-zerv-versioning.yml`, or `[flow].branch_rules` in a `zerv.toml` (read in `rust/src/config/merge.rs`). Then `check-pre-release` picks the wrong schema, and the `with:` lines are fixed text, so the repo needs its own versioning set. That breaks the Library scope rule in `docs/reference/design-principles.md` and "A value several templates must agree on ... is one setting" in "Rules for templates".

## Proposal

One setting on the flow that feeds both the `check-pre-release` lists and zerv's `branch_rules` input.

## Open questions

1. How the setting meets a repo's own `zerv.toml` `[flow].branch_rules`: does the input override it, or does bake read it?
2. Check that `shared-zerv-versioning.yml` runs zerv where it finds the repo's `zerv.toml`.
3. The `release-candidate` `when` in `src/bakelib/spaces/github_actions/_deploy_jobs.py` and its docs name the same branches; they follow the setting too.
