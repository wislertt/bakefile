# 02: Files-only Spaces fail at load when managed content is off

**What to build:** A Space whose only job is writing files carries a marker, and a bakebook that lists one while managed content is off fails when bake loads `bakefile.py`, so a Space can never silently write nothing (spec: Load checks, user stories 15, 16, 21; ADR 0015).

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] A files-only marker (class attribute) is set on the zerv flow, security and Renovate Spaces; `GitHubActionsSpace` and `DvcSpace` do not carry it
- [ ] With the switch off, defining a bakebook that lists a marked Space raises at class definition, naming the Space and both fixes (turn the switch on, or remove the Space); for zerv flow it says `GitHubActionsSpace` keeps actionlint and pin bumps
- [ ] With the switch on, the same bakebooks load
- [ ] A new Space only needs the marker to be covered; the check lives in `BaseSpace`'s subclass-init hook
