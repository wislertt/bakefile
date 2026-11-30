# 02: PythonLibSpace's publish job, and bakefile's test-PyPI jobs in Deployment

Status: resolved

Blocked by: 01

Spec: [zerv flow jobs and sections](../spec.md).

**What to build:** a Python library on the flow publishes to PyPI from cd with no hand-written job, and bakefile's own test-PyPI jobs sit under Deployment without environment.

- [x] `PythonLibSpace` declares `publish-pypi` in cd Deployment without environment (needs zerv versioning, no hard-coded Python version), with the publish reusable workflow; nothing in ci
- [x] A repo on `PythonSpace` alone gets no publish job and no publish workflow
- [x] `TemplateSuite` expected files for the flow with `PythonLibSpace`; pedantic jactionlint passes
- [x] bakefile's bakebook drops the rest of its reusable-workflow override and shows Deployment without environment in ci; its test-PyPI jobs move into the ci and cd `deploy` blocks (ci still gated on the `pre-release` label until 03)
- [x] `bake mc sync` and `bake lint` pass; docs list the publish job

## Comments

- bakefile's test-PyPI jobs and the generated `publish-pypi` drop `python_version: "3.15"`: `publish.yml` falls back to `.python-version`, which is `3.15`. Their secrets comment now matches the library job's.
- bakefile's cd `deploy` block is edited (it adds `publish-test-pypi` after `publish-pypi`), so it no longer follows `PythonLibSpace`'s default for `publish-pypi`; the accepted cost of one block per section.
- `extra` is no longer shown in either workflow; the old `extra` content dropped on sync with the usual note.
- The template suite drops `ReusableWorkflowsSpace` and adds `ZervFlowPythonLibSpace(ZervFlowPythonSpace, PythonLibSpace)`, so only cd gets a `@ZervFlowPythonLibSpace` expected file (ci matches the `PythonSpace` combination). Ticket 05 later dropped the Python cases and brought `ReusableWorkflowsSpace` back as a test-only Space that writes the reusable workflow templates.
- Ticket 05 removed the shipped Python jobs from scope: `PythonLibSpace` declares no `publish-pypi`, and bakefile's bakebook declares it itself through the flow's hook.
