# 10: Retro steps: prune, reports and routing

Status: resolved
Blocked by: 02, 09

Spec: [../spec.md](../spec.md), The retro (stories 47, 48, 51 to 56).

## What to build

The retro steps in `docs/agents/steering.md` gain what the Factory design doc (`src/bakelib/factories/README.md`) plans under "The retro" and principle 10: a prune step (what to read whole, which lines to propose cutting, approval and the commit naming each cut); a check for a rule already written before a Coding standards finding adds a line; reports of each budgeted file's size before and after, of every detached Factory file, and (bakefile's own retro only) of every "(planned)" mark whose code has landed; a Route step that uses the content table as well as the Steering map; and the order of fixes when bake's own text is wrong. This is template text; the wording is a draft.

## Acceptance criteria

- [x] Main seam: sync writes the retro steps with the new steps in the doc's order.
- [x] `docs/agents/steering.md` stays readable in one pass: the PR states its size before and after.
- [x] The steps name the content table by a path or heading the steering check can resolve.
- [x] The doc's marks for the prune step, the reports, the Route step and the wrong-bake-text wording are removed.

## Comments

- `docs/agents/steering.md` grew from 8,223 to 11,362 characters (measured after merging `factory`, which added a map row). Most of the growth is the "Which home for which content" table (about 1,400 characters).
- The content table is fixed text in `docs/agents/steering.md` itself, because a Factory repo does not have the design doc. The Route step names it by its heading.
- The "(planned)" report is fixed text worded for any repo ("in the repo's docs"), not a line only bakefile gets: the template has no seam for one repo's step. The design doc says so.
- 2026-12-10: the "(planned)" report is dropped. Commit 070751c6 removed it from `src/bakelib/factories/managed/steering.md`, and the retro no longer lists "(planned)" marks. Spec story 54 records the drop.
