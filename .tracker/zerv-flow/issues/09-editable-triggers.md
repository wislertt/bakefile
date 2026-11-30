# 09: Editable triggers

Status: ready-for-agent

Blocked by: 08

Spec: [zerv flow jobs and sections](../spec.md), stories 48 to 50. Plan: [zerv flow rework](../plan.md), decision 5 and its section "Triggers".

**What to build:** a company Space or a repo changes when ci and cd run without detaching the file. The body of `on:` in both workflows is one editable block named `events` under `# (editable)`, the way `security.yml` already does it.

- [ ] `ci.yml` and `cd.yml` hold the `events` block; its defaults are today's triggers (`pull_request` with the three types in ci; `push` on `main` and `workflow_dispatch` in cd)
- [ ] A Space changes a default with `set_default("events", ...)` on the file it gets from `super()._get_managed_files()`, for example to add `workflow_dispatch` inputs in cd; the flow's sections still render in that file
- [ ] A repo's edit to the block is kept across syncs
- [ ] `permissions:` and `concurrency:` stay fixed text
- [ ] bakefile's own `ci.yml` and `cd.yml` are synced again: each gains only the marker line, and `bake.lock` gains no `editable.events`
- [ ] Tests through the sync seam for the default, a Space's default and a repo's edit; expected files and block-name snapshots updated (`events` comes first); pedantic jactionlint passes
- [ ] Docs: the managed-content page no longer says ci and cd fix their triggers, and shows a cd example with `workflow_dispatch` inputs
