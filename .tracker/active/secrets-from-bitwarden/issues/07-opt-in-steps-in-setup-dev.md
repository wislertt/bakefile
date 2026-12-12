# 07: Opt-in steps in setup-dev

Status: ready-for-agent

**What to build:** Any setup-dev step can be an **Opt-in step**: it carries a check, an action and the name of its own command. setup-dev and `check-setup-dev` run only the check: the row shows ready, or names the command to run. The tally passes either way, the action never runs, and a dry run asks nothing. The step keeps its name, phase and tier, so a project can add, replace or drop it by name.

**Blocked by:** None (can start immediately)

- [ ] With access present, a ready row; with access missing, a row naming the command; the tally passes in both
- [ ] The action never runs from setup-dev or `check-setup-dev`
- [ ] A dry run prints the step and asks nothing
- [ ] A project can drop or replace an Opt-in step by name
- [ ] Covered through a setup-dev run of a test Space with one Opt-in step
