# 08: One owner per job

Status: ready-for-agent

Blocked by: 07

Spec: [zerv flow jobs and sections](../spec.md), stories 39 to 47, 57 and 60. Plan: [zerv flow rework](../plan.md), decisions 2 and 3, and its sections "Rendering", "Pins", "Job names" and "bakefile's own repo". ADR: [0011](../../../docs/adr/0011-zerv-flow-jobs-declared-per-workflow-and-section.md).

**What to build:** a declared job is fixed text that follows its Space on every sync, and a section's editable block holds only the repo's own jobs. A pin bump or an own job no longer stops a section following its Spaces. The plan's "Why" section has the evidence, and its two checks become tests here.

- [ ] A section renders as its banner, its declared jobs as fixed text in list order, then `# (editable) more jobs below` and one editable block that defaults to empty. Block names stay `versioning`, `test_and_lint`, `deploy_env`, `deploy` and `extra`. A shown section with no declared jobs is the banner, the marker and the block
- [ ] In a declared job, every pinned `uses:` line gets `# (editable) pin` on the line above and an inline editable block around everything after `@`, named by the plan's rule (`pin_<job>_<owner>_<repo>`, with `_2`, `_3` for a repeat in one job). Local paths and lines that already hold a template tag stay as written. Two jobs that give one block name fail naming both jobs
- [ ] After a repo bumps a pin and adds its own job to the section's block, a changed declared job still arrives on the next sync, and the bumped pin and the repo's job are kept; `bake.lock` holds the pin block and the section block, nothing else
- [ ] When a declared job's `uses:` moves to another repository, the repo's stored pin is dropped with the engine's note
- [ ] A job name declared in two sections of one workflow raises from `_get_managed_files()`, before anything is read or written. A job in a block named like a declared job, or like a job in another block of the file, fails in the sync plan. Both are exit 2 with nothing written, both name the two places, and the block message says to remove one of the two
- [ ] A repo takes a declared job over by dropping it in the hook and writing it in the block
- [ ] A section whose block the repo edited and that no longer renders drops its content with a note
- [ ] bakefile's own repo moves by hand with the plan's five steps; afterwards `bake mc sync` writes nothing, `bake lint` passes, and `editable.deploy` in `bake.lock` holds only `publish-test-pypi` for ci and for cd
- [ ] Tests: the sync-seam module and `TestCiCdWorkflows` assert the new layout and the new lock keys; a `TemplateSuite` test Space renders a job with steps and two pinned actions; expected files and block-name snapshots are regenerated and read in review; `oxfmt --check`, pedantic jactionlint, the second sync and the read back to defaults pass for every case
- [ ] Docs: the managed-content page (the ownership rule replaces "The cost of editing a section's block"; pins; taking a job over; "What each Space manages" now says ci and cd end each section in a block), the Spaces page entry, the glossary term **Zerv flow job**, and ADR 0011 (the decision and the Considered Options the plan lists)
