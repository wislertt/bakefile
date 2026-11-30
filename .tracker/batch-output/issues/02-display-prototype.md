# 02: Prototype of the batch display

Status: ready-for-agent

Blocked by: None (can start immediately)

Spec: [dogfood MetaBakebook and a modern batch display](../spec.md), the Solution section and stories 12 to 44.

**What to build:** A throwaway script that plays the planned batch display on fake entries, so the developer sees it move and approves the look before the runners are rewritten. Nothing in this ticket ships.

- [ ] The script lives in the gitignored scratch space and uses Rich only; it touches no code under the source tree
- [ ] It plays a parallel batch on a terminal: running lines with spinner, bold name, dimmed last output line (the command before any output) and elapsed time; `✓ name  time` and `✗ name  exit N  time` result lines; a failure block with a `│` gutter printed above the live lines; the one-line summary with failed names
- [ ] It has scenes for: all passing, one slow entry, one failing entry, output lines wider than the terminal, a narrow terminal, more entries than terminal rows, a fail-fast stop with skipped entries, a sequential batch, a dry run
- [ ] The same scenes can be played with no terminal (piped), showing the plain appended lines
- [ ] **Stop for the developer's review.** Record under Comments what was approved and every change asked for; update the spec where the approved look differs from it
- [ ] If the prototype produced a type shape for the display's events that states the decision better than prose, copy the decision-rich part into the spec's Implementation Decisions
- [ ] The script is deleted when ticket 05 is resolved

## Comments
