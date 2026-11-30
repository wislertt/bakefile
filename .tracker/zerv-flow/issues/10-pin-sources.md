# 10: Pin sources bumped by `bake update`

Status: ready-for-agent

Blocked by: 08

Spec: [zerv flow jobs and sections](../spec.md), stories 52 to 55 and 58. Plan: [zerv flow rework](../plan.md), decision 9 and its section "Pin sources".

**What to build:** the action pins in job text a Space author writes move the way bakelib's own do. A Space lists where its job sources are, and `bake update` bumps the pins in them, in YAML files and in Python strings, before it bumps the rendered workflows. It touches no file ticket 09 touches except the docs page, so the two can run side by side.

- [ ] The pin bumper moves from bakefile's own scripts into the GitHub Actions Spaces and is exported, with its tests. Its behaviour does not change: it finds pins written as owner, repository, a 40 character SHA and a tag comment, with or without an inline editable block after `@`, and asks `actions-up` for the newer pin
- [ ] `GitHubActionsSpace` has a hook that lists job source paths (files or folders), empty by default and extended through `super()`
- [ ] `bake update` bumps the listed sources first, with the Space's minimum age, names each file it changed, then runs `actions-up` on the workflows as today. With nothing listed it runs the same commands as before. In dry-run it only says what it would bump
- [ ] In a project whose Space lists a source with an old pin: after `bake update` and a sync, the source, the rendered workflow and the default agree, and `bake.lock` holds no pin edit for that job
- [ ] A pin written as a bare tag and a local path are left as they are
- [ ] bakefile's own bakebook lists its sources through the hook and keeps regenerating the template suite's expected files after a bump; its private script and the step that called it are gone, and `bake update --dry-run` reports the same sources as before
- [ ] Tests: the bumper with `actions-up` faked, as today; the update step by the commands it runs, next to the Space's other update steps
- [ ] Docs: the managed-content page (pins in your own job text, the hook, the exported function), the bakebook README hooks table, and the contributing notes if they name the old script
