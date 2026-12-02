# 21: Step model ADR and release notes

Spec: [step model](../spec.md).

**What to build:** A reader of the repo finds why the step model is shaped this way, and a downstream repo owner finds every breaking change with a before and after.

**Blocked by:** 17, 18, 19, 20

**Status:** ready-for-agent

- [ ] One ADR records: priorities over named edges, steps alone by default, tier separate from priority, and why the hooks return a named `Steps` collection with verbs where ADR 0011 chose a list.
- [ ] Release notes cover every breaking change with a before and after: the hooks' return type and the three verbs, the removed setup-dev and update override points, the removed fixed-spot hooks, foreach's `--keep-going`, `rustup` leaving `update -ff`, `managed-content-sync` moving to `PRE`, the group headers going away.
- [ ] The docs site covers the stepped commands as a whole: "prefer a priority, use `after=` or `before=` only between two steps of one priority", that a Space does not name a sibling Space's step, and that an alone step between two parallel ones splits their batch.
- [ ] `GLOSSARY.md` holds every term settled in Lock terms, Built-in step audit and Run summary, and no entry still names a fixed-point step.
- [ ] `bake lint --slow` and `bake test` pass.
