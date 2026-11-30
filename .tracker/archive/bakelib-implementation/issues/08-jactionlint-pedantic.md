# 08: Workflow templates pass jactionlint pedantic, then the default flips

Status: resolved

Blocked by: 02

Spec: [bakelib restructure](../spec.md). Decided in: [Split GitHubActionsTools](../../bakelib-restructure/issues/03-split-github-actions.md).

**What to build:** every workflow bakelib renders passes jactionlint pedantic, and `GitHubActionsSpace` lints with pedantic by default.

- [x] Every workflow template's rendered output passes pedantic (about 67 findings across 7 templates at planning time: `require-shell`, `mutable-runner-label`, `undocumented-permissions`, `template-injection`, `self-repository`, `secrets-outside-env` and others)
- [x] Runner labels become fixed versions (`ubuntu-24.04`) inside the existing editable `runs-on` blocks; no block renamed (snapshots unchanged); no managed `jactionlint.yaml`
- [x] A test runs the rendered template cases through pedantic
- [x] `jactionlint_profile` defaults to `"pedantic"`, then bakefile's own workflows pass `bake lint`
- [x] Expected files regenerated and reviewed; docs mention the default

## Comments

- 2026-11-28: The pedantic check is `TemplateSuite.assert_passes_jactionlint(case, project_dir, profile="pedantic")` (runs with `--strict-exit`, so info and warn findings fail too). `test_templates.py` runs it over the workflow cases plus a test-local `ReusableWorkflowsSpace` that renders `test.yml`, `pre-commit.yml` and `publish.yml` while no bakelib Space owns them; ticket 09 deletes that Space and `REUSABLE_WORKFLOWS` once the catalog owns those files.
- 2026-11-28: Reusable workflows now set `permissions: contents: read` and `defaults.run.shell: bash` at the top (so Windows test steps run in bash, not pwsh). `test.yml` wires the unused `upload_coverage` input into the codecov step and gates sonarqube on `runner.os == 'Linux'` instead of `matrix.os == 'ubuntu-latest'`; `test_os` defaults to `ubuntu-24.04, windows-2025, macos-26`.
- 2026-11-28: For ticket 09's catalog jobs: pedantic wants `uses: $/.github/workflows/<file>` (self-repository syntax, github.com runners 2.336.0+), `if: ${{ ... }}` wrapping, and a comment on every permission above read. Secrets passed to a reusable workflow trip `secrets-outside-env`; bakefile's own `ci.yml`/`cd.yml` jobs carry `# jactionlint ignore=secrets-outside-env` above `secrets:` until they move to environments. The catalog needs the same or an environment-based design.
