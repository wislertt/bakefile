# Factory steering on a GitHub tracker

Status: needs-triage

Raised on 2026-12-07 during factory-steering, which covers the local-markdown tracker only. Needs a grilling before any spec. The work repos track specs and tickets in GitHub Issues, so this is a real target.

## Open questions

- Where Retro notes go when there is no `.tracker/active/<slug>/retro/`: a committed folder anyway, issue comments, or the PR body (factory-steering rules out PR comments for now).
- What "completed" and "archive" mean: closed issues, a closed parent issue, a label.
- How retro marks notes as read: deleting committed files works on git; issue comments need another acknowledgement.
- Whether the tracker lint check has a GitHub equivalent (label or `Status` hygiene through `gh`), or none.
- Which `steering.md` map rows a GitHub tracker contributes, and what `docs/agents/issue-tracker.md` says.
- Whether `LocalMarkdownWithGitHubTrackerFactory` (local tickets, GitHub on request) keeps the factory-steering behaviour or is redesigned with the GitHub-only variant.
