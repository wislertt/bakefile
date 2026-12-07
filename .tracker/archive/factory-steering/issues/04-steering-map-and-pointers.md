# 04: `steering.md`, the Steering map and the `AGENTS.md` pointers

Status: resolved
Blocked by: 01

Spec: [../spec.md](../spec.md), user stories 1 to 12, 17 to 36, 49 to 51 and 59; "Terms", "`steering.md`", "`AGENTS.md` and `CODING_STANDARDS.md`", "Retro notes format", "Editable blocks".

## What to build

`BaseFactory` writes `docs/agents/steering.md`: the maintenance rules (about ten lines, positive, ending with a pointer to `writing-for-agents`), the Retro notes section (labels table with routing, locations and names, writing rules), "Running a retro" (archive completed specs, read notes in `archive/` and any session log, route through the map for approval, delete what was read and commit as `chore(retro): …` when asked), and the Steering map (File, Load, Read by, Edit when), with rows from `BaseFactory`, rows from the tracker variant for its own files, and an editable block for the repo's rows.

The bake-written Agent skills section of `AGENTS.md` gains the Steering files paragraph: read `steering.md` before a retro or a steering edit; write Retro notes before opening a PR or resolving a ticket. The trailing "this repo's own notes" blocks go from `AGENTS.md` and `domain.md`, and `domain.md`'s "read first" becomes managed. The Shared glossary's Factory topic gains Steering file, Steering map and Retro notes. bakefile fills its repo rows.

From this ticket on, implementers of this spec write Retro notes in `.tracker/active/factory-steering/retro/`.

## Acceptance criteria

- [x] Main seam: `mc sync` writes `steering.md`; the repo-rows block survives a re-sync; each variant's rows appear; the `AGENTS.md` paragraph is present; trailing blocks are gone; the three glossary terms render.
- [x] Template suite: expected files and block snapshots for `steering.md`, `AGENTS.md`, `domain.md` and the Shared glossary.
- [x] bakefile: `bake mc sync` applied, repo rows list its docs, `bake lint` passes.
- [x] This ticket's own Retro notes file written. Path in Comments.

## Comments

- Implemented on `worktree-agent-a5e778d088a1fe3dd`. `BaseFactory` writes `docs/agents/steering.md` (template `src/bakelib/factories/managed/steering.md`, rows in `src/bakelib/factories/steering.py`). The tracker variant adds its rows, the Retro notes locations and retro steps 1 and 2 through `_get_tracker_steering_rows()`, `_get_retro_notes_location()` and `_get_retro_read_steps()` (text in `src/bakelib/factories/tracker/retro-*.md`). The repo rows are their own table in the editable block `repo`, since oxfmt pads a table to its widest cell.
- `AGENTS.md` gains a fixed "Steering files" section; the trailing `repo` blocks in `AGENTS.md` and `domain.md` are gone and `domain.md`'s read-first list is managed. Shared glossary Factory topic gains Steering file, Steering map, Retro notes. `docs/site/bakelib/factories.mdx` updated.
- Tests: `TestSteering` in `tests/unit/bakelib/factories/test_factory.py`; template suite expected files and block snapshots for `steering.md`, `agents.md`, `domain.md` and the Shared glossary. Unit suite 4854 passed; `bake lint` passes.
- bakefile: `bake mc sync` applied; repo rows list architecture, the three package READMEs, `tests/README.md`, `managed-content.mdx`, `CONTRIBUTING.md` and the `software-factory` skill.
- Retro notes: `.tracker/active/factory-steering/retro/2026-12-07-04-implement.md`.
