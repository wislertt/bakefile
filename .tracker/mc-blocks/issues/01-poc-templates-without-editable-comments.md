# 01: PoC: every Template without `(editable)` comments, and one observed upgrade

**What to build:** A proof, on branch `prototype/mc-blocks`, that everything bake ships can lose its `(editable)` comments with the layouts the spec names, and a record of what a maintainer sees on upgrade. This ticket produces findings, not production code: the later tickets build from its record. The verdicts in the spec about which blocks can merge came from reading code, and the last attempt at this (all comments removed with no other change) failed 41 of 59 template cases, so nothing here counts until it has run.

Try, per Template, the layout the spec decides: one `workflow_keys` block at the top of the seven workflows, jobs blocks at the top of `jobs:` and of each zerv section, a fixed `with:` for trivy, one merged block in `oxfmt.config.ts` first, and one plain comment line in `.gitignore` and before the last block of `.pre-commit-config.yaml`. Where the spec leaves the choice open (steps blocks, `gitleaks_env` with `gitleaks_steps`, `extends` with `repo` in `renovate.json5`, the wording of the two plain lines, the legend wording), pick what works and write down why.

Then run one real upgrade: a temp repo synced with the current release layout, with edits in blocks that will merge or move, upgraded to the PoC layout with the previous first line no longer read.

Record the findings under `## Answer` in this ticket.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] All 59 template cases load, render, read edits back, and are unchanged by a second sync
- [ ] Every rendered case passes oxfmt, and every workflow passes jactionlint
- [ ] No rendered case, generated git hook entry or generated zerv section contains an `(editable)` comment
- [ ] A company Space that fills the `jobs` Template hook of the security workflow still renders
- [ ] The answer lists, per Template, the layout that works, and names every block that is merged, renamed or moved
- [ ] The answer gives the wording of the two plain comment lines, and confirms the gitignore stack section is still found
- [ ] The answer records the upgrade run: the commands, bake's output, what was dropped, and the shortest sequence that leaves the repo clean
- [ ] If the upgrade needs more than one documented command, that is raised with the developer before any later ticket writes the upgrade note
- [ ] The prototype branch holds the work; nothing lands on `mc-blocks` from this ticket except its answer
