# 04: Managed `CONTRIBUTING.md`

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), `CONTRIBUTING.md` (stories 28 to 36).

## What to build

`bake mc sync` writes `CONTRIBUTING.md` as a Managed file, as the Factory design doc (`src/bakelib/factories/README.md`) describes under `CONTRIBUTING.md`: Read first (pointers to `CODING_STANDARDS.md`, `GLOSSARY-MAP.md` and `docs/adr/`), Setup and checks (the quick and slow check commands, `bake setup-dev`, `bake update`, `bake --help`), Tickets (a new seam with an empty default, filled by the ticket tracker variant), and a "More to read" Editable block. A hand-written file is taken over into that block. The file gets a bake row on the Steering map and has no budget. The Workflow part is the next ticket.

## Acceptance criteria

- [x] Main seam: sync writes the file with its parts in order; a second sync changes nothing; an edited block survives a resync.
- [x] With the local markdown tracker the Tickets part says where work is tracked. The base Factory's own text names no tracker.
- [x] A hand-written `CONTRIBUTING.md` is taken over with its text in the Editable block.
- [x] The Steering map lists the file as a bake row, and a repo row for the same file is reported or dropped as the map check already does for a duplicate.
- [x] bakefile's file is taken over with its content kept (the cleanup is ticket 11), `bake lint` passes, and the doc's marks for the parts built here are removed.

## Comments

- The `CONTRIBUTING.md` row on the Steering map is pointed, so the `steering` lint step needs `AGENTS.md` to reach it. The `AGENTS.md` template gained one line under Agent skills ("Contributing") for that. Ticket 06 replaces it with the Commands part's pointer.
- A repo row for the same file is dropped by the map check without a report, as for any duplicate. bakefile's own repo row for `CONTRIBUTING.md` is removed.
- A take-over drops the hand file's `# Contributing` title, because bake writes the same line above the block. The rest of bakefile's file is kept under "More to read".
- The Workflow part has no hook yet. The doc keeps "(planned)" on its row and its bullet for ticket 05.
