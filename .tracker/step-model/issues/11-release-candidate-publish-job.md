# 11: Release candidate publish job

Spec: [step model](../spec.md). Decision detail: [rc release to PyPI](09-rc-release-to-pypi.md).

**What to build:** A pull request from a `release/*` branch that carries the `pre-release` label publishes its version to PyPI on every push, so a downstream repo can install that release candidate by its exact version. Nothing is published without the label.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] The ci workflow has a `publish-pypi` job in its editable block, beside the Test PyPI job, that calls the publish workflow with the PyPI registry and token.
- [ ] It runs only under the condition that creates the pre-release tag today (the label on a `release/*` or `develop` pull request), and uses zerv's PEP 440 version unchanged.
- [ ] It does not wait for the test or pre-commit jobs. The Test PyPI job and the tag job are unchanged.
- [ ] No bakelib template or zerv flow job changes: `bake mc sync` reports no drift in other repos' terms, and `bake lint --slow` passes here (jactionlint).
- [ ] `CONTRIBUTING.md` describes the procedure: green CI first, then the label and a rerun; removing the label pauses publishing; a repo opts in by exact pin and leaves by changing it to `>=` the final version; the exact-version `mise use -g` for a global trial; zerv and data-kit need final lower bounds first.
