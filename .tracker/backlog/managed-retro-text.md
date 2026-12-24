# The bakelib retro template and debrief rules lag behind

Status: needs-triage

Label: Stale steering.

## Four retro principles

Add to the retro steps bakelib writes (`src/bakelib/factories/tracker/retro-read-steps.md` and `src/bakelib/factories/managed/steering.md`). agent-home adopted them for every repo on 2026-12-24:

- **Convergence**: before editing a rule, read that rule's git history. A rule that was added, removed and added again is settled by finding why it flips.
- **Repeat**: a problem an earlier retro already fixed gets a stronger enforcer (a test, a lint rule, a script), not more text.
- **Fix held**: first check whether the last retro's fixes held.
- **Last retro**: each repo records the time of its last retro in a committed file, so any machine or chat can tell whether a new one is due.

## Review debrief with nothing to report

`docs/agents/debrief.md` says to write no file when nothing is left, but `bake lint` refuses a review-fix debrief in a folder with no review debrief. The specs `design-principles-factory`, `local-files-in-worktree` and `release-age-delay` all lack a review debrief. Settle which rule holds.

## Debrief commit against "Do not commit automatically"

`docs/agents/debrief.md` says a session commits its debrief with its work, while this repo's `AGENTS.md` rules say "Do not commit automatically". Settle what a run that may not commit does with its debrief.

## Related

"Seams for the retro text" in agent-home's `wiki/00-gtd/02-someday-maybe/repos/bakefile.md` covers the same text.
