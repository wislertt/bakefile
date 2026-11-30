# 08: One owner per job

Status: resolved

Blocked by: 07

Spec: [zerv flow jobs and sections](../spec.md), stories 39 to 47, 57 and 60. Plan: [zerv flow rework](../plan.md), decisions 2 and 3, and its sections "Rendering", "Pins", "Job names" and "bakefile's own repo". ADR: [0011](../../../../docs/adr/0011-zerv-flow-jobs-declared-per-workflow-and-section.md).

**What to build:** a declared job is fixed text that follows its Space on every sync, and a section's editable block holds only the repo's own jobs. A pin bump or an own job no longer stops a section following its Spaces. The plan's "Why" section has the evidence, and its two checks become tests here.

- [x] A section renders as its banner, its declared jobs as fixed text in list order, then `# (editable) more jobs below` and one editable block that defaults to empty. Block names stay `versioning`, `test_and_lint`, `deploy_env`, `deploy` and `extra`. A shown section with no declared jobs is the banner, the marker and the block
- [x] In a declared job, every pinned `uses:` line gets `# (editable) pin` on the line above and an inline editable block around everything after `@`, named by the plan's rule (`pin_<job>_<owner>_<repo>`, with `_2`, `_3` for a repeat in one job). Local paths and lines that already hold a template tag stay as written. Two jobs that give one block name fail naming both jobs
- [x] After a repo bumps a pin and adds its own job to the section's block, a changed declared job still arrives on the next sync, and the bumped pin and the repo's job are kept; `bake.lock` holds the pin block and the section block, nothing else
- [x] When a declared job's `uses:` moves to another repository, the repo's stored pin is dropped with the engine's note
- [x] A job name declared in two sections of one workflow raises from `_get_managed_files()`, before anything is read or written. A job in a block named like a declared job, or like a job in another block of the file, fails in the sync plan. Both are exit 2 with nothing written, both name the two places, and the block message says to remove one of the two
- [x] A repo takes a declared job over by dropping it in the hook and writing it in the block
- [x] A section whose block the repo edited and that no longer renders drops its content with a note
- [x] bakefile's own repo moves by hand with the plan's five steps; afterwards `bake mc sync` writes nothing, `bake lint` passes, and `editable.deploy` in `bake.lock` holds only `publish-test-pypi` for ci and for cd
- [x] Tests: the sync-seam module and `TestCiCdWorkflows` assert the new layout and the new lock keys; a `TemplateSuite` test Space renders a job with steps and two pinned actions; expected files and block-name snapshots are regenerated and read in review; `oxfmt --check`, pedantic jactionlint, the second sync and the read back to defaults pass for every case
- [x] Docs: the managed-content page (the ownership rule replaces "The cost of editing a section's block"; pins; taking a job over; "What each Space manages" now says ci and cd end each section in a block), the Spaces page entry, the glossary term **Zerv flow job**, and ADR 0011 (the decision and the Considered Options the plan lists)

## Comments

- Rendering is `_sections()` in `zerv_flow.py`; pins are `_pinned()`, which matches a job text line against `PINNED_USES` (optional `- `, `uses: owner/repo[/path]@ref`, an optional comment) and skips a line that holds a template tag. Job text is template text: a job may carry its own `{% editable %}` block, and `insert()` and the parser reject a block name used twice.
- Pin block names are unique per workflow, not per file pair: ci and cd both have `pin_zerv_versioning_wislertt_zerv`. A second job that gives a taken name fails with both job names, also when the two calls are in one job (`r` twice and a repository named `r_2`).
- Declared clashes (twice in one section, two sections) raise from `_declared_jobs()`, called by `_sections()` in `_get_managed_files()`. `_managed_content()` calls the hook a second time to hand the declared names to the block check, `_check_block_jobs()`, which reads only the five section blocks.
- The templates `ci.yml` and `cd.yml` did not change, so ticket 09 adds the `events` block there and one line to each block-name snapshot.
- The test Space for a job with steps is `ZervFlowStepsSpace` in `test_templates.py`. Its two pins are in a test file, so `scripts/template_pins.py` (and ticket 10's sources hook, unless a repo lists the tests) does not bump them.
- Sync-seam tests for this ticket are `TestOneOwnerPerJob` in `test_zerv_flow.py`. The helpers `MORE_JOBS`, `PIN` and the `*_BANNER` constants there spell the layout.
- bakefile's own repo moved with the plan's five steps. `editable.deploy` holds only `publish-test-pypi` for ci and for cd, and no pin block is stored, since every rendered pin equals its default.
- A Space change and an unlocked hand edit in one sync still stop with the engine's "the file changed since bake.lock was written" error, now also for declared job text, since it is fixed text. `bake lint` and every writing command relock, so this needs both to land between two relocks.
