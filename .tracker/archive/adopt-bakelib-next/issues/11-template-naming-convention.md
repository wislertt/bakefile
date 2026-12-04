# 11: Template naming convention and guideline

**What to build:** Every shipped template follows one naming convention for editable blocks and template hooks, and the rules for writing templates are documented where Space authors find them (spec: Template conventions, user stories 39 to 43).

**Blocked by:** 10

**Status:** resolved

- [x] Workflow-level blocks have no prefix; job-level blocks are `<job id in snake case>_<thing>` with the full job id
- [x] Every `uses:` pin block is `pin_<job>_<owner>_<repo>`
- [x] Every workflow has a `jobs` block and every job a `<job>_steps` block; non-workflow catch-all blocks are `repo`
- [x] Template hooks are named after what goes in; a hook inside a block has the block's name (`space_hooks` becomes `pre_commit_hooks`)
- [x] Python that inserts by hook name or reads blocks by name follows the renames
- [x] Block snapshots and expected outputs updated; a sync test shows a renamed block's stored content is dropped with a note
- [x] "Rules for templates" in the bakelib managed-content docs covers what must be editable, the naming convention and comment markers, and is linked from `CODING_STANDARDS.md` and `AGENTS.md`
- [x] Release notes list every rename

## Comments

- ci.yml and cd.yml get no separate `jobs` block: each section already ends in a block for the repo's own jobs (the versioning section is always shown), and a trailing `jobs` block rendered a second `# (editable) more jobs below` right after the last section's. Recorded as the exception in "Rules for templates". Revisit if the spec means a literal `jobs` block there too.
- Zerv flow section jobs (fixed job text from the jobs files, mostly `uses:` calls) get no `<job>_steps` block; a repo takes a job over in the section's block instead.
- `zerv_flow_sections` already names what goes in, so it is not renamed (a replaced ci/cd template keeps working).
- `test.yml`'s `python_versions` and `target_python_version` are workflow-level (`on.workflow_call.inputs`), so they lose the `test_` prefix.
- New `repo` catch-alls in `oxfmt.config.ts` and `.releaserc.mjs`; `pre-commit-config.yaml` and `gitignore` already had one; renovate's `rules` became `repo`.
