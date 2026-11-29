# 16: Release gate

Status: ready-for-human

Blocked by: 03, 05, 06, 07, 09, 10, 12, 13, 14, 15

Spec: [bakelib restructure](../spec.md). Decided in: [Implementation slicing](../../bakelib-restructure/issues/12-implementation-slicing.md).

**What to build:** confidence that `refactor/bakelib-restructure` is ready to merge into `main` as one patch release.

- [ ] The branch's CI is green
- [ ] Every new or renamed Space run for real with the `bakebook2` pattern, TEMP blocks removed afterwards
- [ ] bakefile's own `bakefile.py` runs on the new classes: zerv flow, Factory, and managed `.pre-commit-config.yaml` (`GLOSSARY.md` stays hand-written: ticket 11 moved out of scope)
- [ ] zerv and one Node repo upgraded against the branch through a git dependency, with green CI (company repos are not in the gate)
- [ ] Squash merge into `main` when you say so
