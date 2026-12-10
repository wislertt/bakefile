# Factory steering on a GitHub tracker

Status: needs-triage

Raised on 2026-12-07 during factory-steering, which covers the local-markdown tracker only. Needs a grilling before any spec. The work repos track specs and tickets in GitHub Issues, so this is a real target.

## Open questions

- Where Retro notes go when there is no `.tracker/active/<slug>/retro/`: a committed folder anyway, issue comments, or the PR body (factory-steering rules out PR comments for now).
- What "completed" and "archive" mean: closed issues, a closed parent issue, a label.
- How retro marks notes as read: deleting committed files works on git; issue comments need another acknowledgement.
- Whether the tracker lint check has a GitHub equivalent (label or `Status` hygiene through `gh`), or none.
- Which `steering.md` map rows a GitHub tracker contributes, and what `docs/agents/issue-tracker.md` says.
- `LocalMarkdownWithGitHubTrackerFactory` (local tickets, GitHub on request) was removed on 2026-12-08 to settle the local tracker first; design any GitHub variant fresh. Its last version is in git history (`src/bakelib/factories/tracker/local_markdown.py` before the removal).
- Whether GitHub also needs a git host slot (PR rules, `gh` for PRs, `prs_as_requests`), designed together with the GitHub tracker so one product's text is not split across two variants.
