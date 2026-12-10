# 06: New `AGENTS.md` layout

Status: resolved
Blocked by: 02, 04

Spec: [../spec.md](../spec.md), `AGENTS.md` layout (stories 1 to 15).

## What to build

`AGENTS.md` gets the layout in the Factory design doc (`src/bakelib/factories/README.md`), under `AGENTS.md`: an `intro` Editable block (title and what the repo is), fixed Commands (quick check, slow check, a pointer to `CONTRIBUTING.md`), fixed "Read before" pointers to `CODING_STANDARDS.md` and `docs/agents/steering.md`, the `body` Editable block (the repo's pointers and rules), then the rewritten Agent skills part with one line per fact. The draft of the Agent skills text is in `research/agents-md.md`. Placeholder text in both blocks shows the expected content and the form of a pointer and of a rule. An upgraded repo keeps its `body`, and sync tells the maintainer to move the title lines to `intro`.

## Acceptance criteria

- [x] Main seam: sync writes the parts in the doc's order; a second sync changes nothing; both blocks survive a resync.
- [x] A repo with today's one-block file keeps the content of `body` after sync, and the sync output says to move the title lines to `intro`.
- [x] Every pointer bake writes reads "Read `path` before case". The Issue tracker and Triage labels lines still come from the ticket tracker variant.
- [x] Bake's text in the file is no longer than before the change (measured in the PR).
- [x] The steering check passes on the new file: no dead path, every pointer on the Steering map, within the character budget.
- [x] bakefile is resynced with its title lines moved to `intro` and `bake lint` passes (the content cleanup is ticket 11); the doc's marks for these parts are removed.

## Comments

- Bake's text is the synced file of a fresh repo with the local markdown tracker, minus the default text of its Editable blocks. Before this ticket (integration branch, with ticket 04's interim Contributing line): 1,182 characters. After: 1,180. Before ticket 04 it was 1,090, which the new layout does not meet: Commands, the "Read before" heading and a second marker line add about 250 characters and the Agent skills rewrite saves about 160.
- The Agent skills text differs from the draft in `research/agents-md.md` where the draft's pointer was not in the form "Read `path` before case": Triage labels, Retro notes and Retro now name a case, and the Domain docs line no longer names `GLOSSARY-MAP.md` (`docs/agents/domain.md` does).
- Sync says to move the title lines in a managed sync step, `agents-md-intro`, while the `body` block opens with a `# ` title. It also fires after a hand-written `AGENTS.md` is taken over with `--force`, since the whole file lands in `body`.
