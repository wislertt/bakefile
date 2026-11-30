# 04: Versioning shapes in ci

Status: resolved

Blocked by: 01

Spec: [zerv flow jobs and sections](../spec.md).

**What to build:** a repo picks its ci versioning shape by returning one template, and a company Space ships its own.

- [x] `_get_zerv_versioning()` on the flow Space returns the `ManagedFile` whose text is the default of the ci `versioning` block; `ZERV_PRE_RELEASE` (default: pre-release label check, zerv versioning with the label-switched schema, pre-release tag) and `ZERV_MINIMAL` (zerv versioning only) ship as constants
- [x] A custom template returned by a Space renders as the block's default
- [x] cd versioning stays a fixed default block
- [x] The clash error covers versioning job names
- [x] Tests through the sync seam for both shapes and a custom one; `TemplateSuite` renders each shape through a test Space; pedantic jactionlint passes
- [x] Docs describe the shapes and how to return a custom one

## Comments

- The shapes are templates in `bakelib/spaces/github_actions/managed/` (`zerv-versioning-pre-release.yml`, `zerv-versioning-minimal.yml`), jobs at column 0 like a section job's text; the flow indents them into ci's `versioning` block through `set_default`, so ci's own template now has an empty `versioning` block.
- Because the flow always sets ci's default, the flow-alone expected file is renamed `ci.yml@ZervFlowGitHubActionsSpace.expected` (content unchanged); `ZervFlowMinimalSpace` in `test_templates.py` renders the minimal shape.
- `TemplateSuite` counts a template a Space returns from `_get_zerv_versioning()` as used, so a company Space's shape file in its `managed/` folder does not fail "no Space writes it".
- The clash check reads job names from the rendered `versioning` block of ci and cd, so cd's fixed versioning jobs (`semantic-release`, `zerv-versioning`, `create-version-prefix-tags`) are covered too; the error names the `versioning` section.
