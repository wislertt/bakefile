# 09: Upgrade note, ADRs and the full check

**What to build:** The release is ready to ship. The managed-content page has one upgrade note for this release, written from the upgrade recorded in ticket 01: it lists every block that was merged, renamed or moved, says that stored edits for those blocks are dropped and that `git diff` shows them, and gives the commands. ADR 0006 and ADR 0011 use the new first line and the new layout. No doc, test name or message still describes the list output or an `(editable)` comment as current behaviour. `GLOSSARY.md` does not change.

**Blocked by:** 03, 04, 07, 08

**Status:** ready-for-agent

- [ ] The upgrade note matches what ticket 01 observed, block by block
- [ ] Following the note on a repo synced with the previous layout leaves `bake lint` green
- [ ] ADR 0006 and ADR 0011 are updated
- [ ] A search of the repo finds no leftover wording about the list output, the old first line or `(editable)` comments as current behaviour
- [ ] `bake lint --slow`, `bake test` and `bake mc sync` pass on the branch, with the results reported
- [ ] bakefile's own Managed files are synced to the new layout
