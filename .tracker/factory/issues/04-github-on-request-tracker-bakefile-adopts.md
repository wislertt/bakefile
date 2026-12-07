# 04: GitHub-on-request tracker variant, and bakefile adopts the Factory

Status: ready-for-agent
Blocked by: 02

Spec: [../spec.md](../spec.md), "Local markdown with GitHub Issues on request" and "bakefile adoption".

## What to build

`LocalMarkdownWithGitHubTrackerFactory`, a subclass of `LocalMarkdownTrackerFactory` only, with a `github_issues_repo` bakefile value. Its steering files and Agent skills paragraph add "GitHub Issues on `<repo>` only when I ask" and the `gh` commands, so agents default to local tickets and know how to file on GitHub. bakefile's own bakebook then lists `BaseFactory` and this variant, and `bake mc sync --force` takes over its hand-written steering files.

## Acceptance criteria

- [ ] Main seam: the variant fills the ticket tracker slot once; its files carry the GitHub text with the configured repo; the plain local variant's files do not.
- [ ] Template suite: expected files for the variant's templates.
- [ ] Live 1: on bakefile, `bake mc sync --force`, then `git diff docs/agents AGENTS.md`; only managed header lines and block markers added, no other `-` lines. Diff in Comments.
- [ ] Live 2: a second `bake mc sync` reports up to date; `git status` shows only the intended files; `bake lint` passes.
- [ ] Factories docs page covers the variant.

## Comments
