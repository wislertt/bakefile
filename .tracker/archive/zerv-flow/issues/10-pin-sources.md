# 10: Pin sources bumped by `bake update`

Status: resolved

Blocked by: 08

Spec: [zerv flow jobs and sections](../spec.md), stories 52 to 55 and 58. Plan: [zerv flow rework](../plan.md), decision 9 and its section "Pin sources".

**What to build:** the action pins in job text a Space author writes move the way bakelib's own do. A Space lists where its job sources are, and `bake update` bumps the pins in them, in YAML files and in Python strings, before it bumps the rendered workflows. It touches no file ticket 09 touches except the docs page, so the two can run side by side.

- [x] The pin bumper moves from bakefile's own scripts into the GitHub Actions Spaces and is exported, with its tests. Its behaviour does not change: it finds pins written as owner, repository, a 40 character SHA and a tag comment, with or without an inline editable block after `@`, and asks `actions-up` for the newer pin
- [x] `GitHubActionsSpace` has a hook that lists job source paths (files or folders), empty by default and extended through `super()`
- [x] `bake update` bumps the listed sources first, with the Space's minimum age, names each file it changed, then runs `actions-up` on the workflows as today. With nothing listed it runs the same commands as before. In dry-run it only says what it would bump
- [x] In a project whose Space lists a source with an old pin: after `bake update` and a sync, the source, the rendered workflow and the default agree, and `bake.lock` holds no pin edit for that job
- [x] A pin written as a bare tag and a local path are left as they are
- [x] bakefile's own bakebook lists its sources through the hook and keeps regenerating the template suite's expected files after a bump; its private script and the step that called it are gone, and `bake update --dry-run` reports the same sources as before
- [x] Tests: the bumper with `actions-up` faked, as today; the update step by the commands it runs, next to the Space's other update steps
- [x] Docs: the managed-content page (pins in your own job text, the hook, the exported function), the bakebook README hooks table, and the contributing notes if they name the old script

## Comments

- The bumper is `bump_action_pins(paths, min_age_days)` in `src/bakelib/spaces/github_actions/action_pins.py`. New next to the move: a path may be a folder, searched for `.yml`, `.yaml` and `.py` files; a file listed by itself is read whatever its suffix. The pin pattern and the `actions-up` call did not change.
- The hook is `_get_action_pin_sources()`. The step is `_bump_action_pin_sources()`, which returns the changed files; `_update_project()` calls it before `_actions_up()`. bakefile's bakebook overrides the step to regenerate the template suite's expected files when something changed.
- bakefile's `bake --dry-run update` now prints `Would bump action pins in src (dry run)` just before `actions-up --yes --min-age 3`, where it printed `Would bump action pins in templates under src/ (dry run)` after the locked pins. Every other line is the same.
- A source belongs in the bakebook of the repo that holds it. A company Space that listed a path inside its installed package would have `bake update` rewrite files in the environment of every repo that uses it; the docs say so, nothing enforces it.
- The whole run (sources, rendered workflow, sync, lock) is `TestPinSources` in `test_zerv_flow.py`; the step's commands are in `test_github.py`.
