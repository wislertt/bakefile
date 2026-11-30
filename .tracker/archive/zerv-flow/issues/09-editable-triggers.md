# 09: Editable triggers

Status: resolved

Blocked by: 08

Spec: [zerv flow jobs and sections](../spec.md), stories 48 to 50. Plan: [zerv flow rework](../plan.md), decision 5 and its section "Triggers".

**What to build:** a company Space or a repo changes when ci and cd run without detaching the file. The body of `on:` in both workflows is one editable block named `events` under `# (editable)`, the way `security.yml` already does it.

- [x] `ci.yml` and `cd.yml` hold the `events` block; its defaults are today's triggers (`pull_request` with the three types in ci; `push` on `main` and `workflow_dispatch` in cd)
- [x] A Space changes a default with `set_default("events", ...)` on the file it gets from `super()._get_managed_files()`, for example to add `workflow_dispatch` inputs in cd; the flow's sections still render in that file
- [x] A repo's edit to the block is kept across syncs
- [x] `permissions:` and `concurrency:` stay fixed text
- [x] bakefile's own `ci.yml` and `cd.yml` are synced again: each gains only the marker line, and `bake.lock` gains no `editable.events`
- [x] Tests through the sync seam for the default, a Space's default and a repo's edit; expected files and block-name snapshots updated (`events` comes first); pedantic jactionlint passes
- [x] Docs: the managed-content page no longer says ci and cd fix their triggers, and shows a cd example with `workflow_dispatch` inputs

## Comments

- Only the two templates changed: `events` wraps the body of `on:` in `ci.yml` and `cd.yml`. No code in `zerv_flow.py` changed, since `set_default()` on the file from `super()._get_managed_files()` already works on a file that got its sections inserted.
- A default given to `set_default("events", ...)` is written as it stands in the file, so it carries the four spaces of indentation under `on:`.
- A Space's new default and an unlocked hand edit to the block in one sync stop with the engine's "the file changed since bake.lock was written" error, like any block (see ticket 08's last note). The repo's-edit tests relock between the two.
- Sync-seam tests are `TestTriggers` in `test_zerv_flow.py`. `set_default("permissions", ...)` on ci fails there with "there is no editable block", which is the check that `permissions:` stays fixed.
- The page's general sentence on managed workflows ("the `name`, `on`, job headers and steps are fixed") was left as is, to stay clear of ticket 10, which may edit that line for pins. It is now loose for ci and cd (it already was for security); the zerv flow section states their triggers.
