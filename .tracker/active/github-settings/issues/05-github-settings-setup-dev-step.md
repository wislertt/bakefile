# 05: `bake setup-dev` warns when GitHub's labels differ from the file

Status: ready-for-agent

**Blocked by:** 01

**What to build:** With `GitHubSettingsSpace` listed, `bake setup-dev` runs a `github-settings` step that compares the labels in the written `.github/settings.yml` with the repo's labels on GitHub. It warns, never fails, when a listed label is missing on GitHub (the app applies only after the file reaches the default branch; if it has, the app is likely not installed, with the install link) or when GitHub holds a label the file would delete (naming them and pointing to the `labels` block). It skips without a warning when it cannot check. See the spec's "The setup-dev step" and "App install detection".

- [ ] The step is added by `GitHubSettingsSpace` at `project`, tier `project`, run alone after the install batch; it is not an Opt-in step and writes nothing.
- [ ] It returns `Skip` under GitHub Actions, when `gh` is not on the path, and when `gh label list --json name --limit 1000` fails (with gh's first error line); `Skip` adds no warning to the run summary.
- [ ] It reads `labels:` with PyYAML, as `PreCommitSpace` reads its config; a null `labels:` makes no comparison and passes.
- [ ] Names compare exactly, as the app does; matching labels give no warning.
- [ ] Seam 4 tests drive `bake setup-dev` on a mock context with `gh` output stubbed: each skip case, null `labels:`, the missing-label warning, the would-delete warning, and no warning on a match. No test calls GitHub.
- [ ] Docs: the step's row in the setup-dev table of `docs/site/bakelib/spaces.mdx`, and item 2 of the "GitHub settings" part says `bake setup-dev` lists the labels the file would delete.
