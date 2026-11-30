# 06: Every section holds a list of jobs

Status: ready-for-agent

Blocked by: 05

Spec: [zerv flow jobs and sections](../spec.md), stories 4, 7 to 15, 29 to 38 and 51. Plan: [zerv flow rework](../plan.md), decisions 1, 4, 6 and 7, and its sections "Types and the hook" and "Shipped jobs". ADR: [0011](../../../docs/adr/0011-zerv-flow-jobs-declared-per-workflow-and-section.md).

**What to build:** one mechanism for every job. A section's jobs are an ordered list of named jobs, versioning becomes a section like the other four, the gates become exported jobs a declarer adds, and the side structures go. The layout does not change in this ticket: a section is still its banner, its `# (editable) <title>` marker and one block whose default is the section's jobs, so every rendered file stays the same byte for byte.

- [ ] A job is a frozen name and text, and a section's `jobs` is a list of them that renders in list order. `index(name)` on the section gives a job's position and raises, naming the section and the job, when it is absent. A name twice in one section raises from `_get_managed_files()`, naming the section and the job
- [ ] `ZervFlowWorkflow` gains `versioning` as its first section, shown by default. The flow renders all five sections the same way from the value, with no blank line before the first banner; the ci and cd templates keep only the header, `jobs:` and one template hook
- [ ] The flow's own `_get_zerv_flow_jobs()` fills ci's versioning from the pre-release set and cd's from the cd set; a subclass replaces, adds, drops or places a versioning job like any other job, in ci and in cd
- [ ] bakelib's job text is plain YAML files next to the Space, outside `managed/`. An exported reader splits such a file at its column 0 keys into a tuple of jobs in file order, and fails with a clear message on a file it cannot split. The five exported constants of the plan come from it: three sets as tuples, two gates as single jobs. The job text itself does not change; the two versioning templates leave `managed/`
- [ ] The flow adds no gate on its own. The two gates are jobs named `check-deploy-env-labels` and `check-deploy-label` that a declarer puts first in the section; a section renders when it has jobs or `shown`
- [ ] Gone: everything the spec lists under "Removed from the first build", including the read-templates hook on the base Space with `TemplateSuite`'s support for it and its test
- [ ] The job name check still runs on the blocks as sync writes them, without gate special cases: the error names the two sections
- [ ] bakefile's bakebook declares the ci gate instead of setting `shown` on ci's deploy section; after `bake mc sync` its `ci.yml`, `cd.yml` and `bake.lock` are byte-identical, and `bake lint` passes
- [ ] `TemplateSuite`: the flow-alone, minimal and gates expected files keep their content; the test Spaces pick the minimal set and declare the gates through the hook; cd's expected file and block-name snapshot are renamed for the flow Space, because the flow now inserts into cd as well; no other expected file changes
- [ ] Tests through the sync seam: a job placed first, last and between two of a parent Space's jobs, a job replaced in place, a dropped job, `index()` of a missing name, a name twice in one section, the minimal set, a company set of versioning jobs, an extra versioning job in both ci and cd, cleared versioning, gates declared in ci only, and the clash cases (two sections, a versioning job name, a gate job name)
- [ ] Docs: the managed-content page (jobs as an ordered list with the place, replace and drop examples, versioning sets, gates, job text in YAML files, and the read-templates sentences under "Testing templates"), the bakebook README hooks table (drop the read-templates row), and ADR 0011 (the dict, the versioning template and the flow's own gates move to Considered Options)
