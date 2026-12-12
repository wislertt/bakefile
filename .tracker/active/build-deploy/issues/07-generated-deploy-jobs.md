# 07: Generated deploy jobs; `publish.yml` dropped

Status: ready-for-agent

**What to build:** A Library lists its deploy jobs in Python with `_get_deploy_jobs()`, and bakelib renders one deploy job per entry into `ci.yml` or `cd.yml` beside one `build` job, each uploading by trusted publishing with `bake deploy`. The Python Library flow uses them in place of `publish-pypi`, `publish.yml` is no longer produced, and bakefile's own workflows switch over. See the spec's "Generated CI" and ADR 0026.

**Blocked by:** 03, 06

- [ ] `DeployJob(workflow, registry, allow_fail=False, when=None)` and `_get_deploy_jobs()`; the default is one `cd` job to `pypi`; `when` is a fixed set (`pre-release-label`, `release-candidate`)
- [ ] A `deploy` zerv flow job template renders `deploy-{registry}` into the "Deployment without environment" section, with `id-token: write`, checkout, mise, dependencies, setup-path, the `dist-*` download merged into `dist/`, then `bake deploy --registry R`
- [ ] A workflow with any deploy job gets exactly one `build` job calling `build.yml`, and every deploy job needs it; deploy jobs run in parallel
- [ ] `allow_fail` renders as job-level `continue-on-error: true`
- [ ] The rendered deploy jobs share one editable pin block per action
- [ ] The Python Library flow no longer has `publish-pypi`; `publish.yml` is no longer produced, so sync deletes it or keeps an edited copy with a note
- [ ] bakefile's bakebook lists `cd`/`pypi`, `cd`/`test-pypi` (allow fail), `ci`/`test-pypi` (pre-release label, allow fail) and `ci`/`pypi` (release candidate); its hand-written publish jobs and `shown = True` are gone; its `ci.yml` and `cd.yml` are regenerated and pass `bake lint`
- [ ] Tests at the rendered-files seam cover the default list, bakefile's list, each `when`, `continue-on-error`, the shared pins and `publish.yml`'s removal
- [ ] The managed-content docs and the release note describe the deploy jobs and the `publish.yml` removal
