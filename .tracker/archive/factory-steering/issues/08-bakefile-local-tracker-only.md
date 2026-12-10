# 08: bakefile uses the local tracker only

Status: resolved
Blocked by: 03, 05

Spec: [../spec.md](../spec.md), "`.tracker/` layout and tracker variant" and Out of Scope (GitHub trackers out of scope, decided 2026-12-07).

## What to build

bakefile's `bakefile.py` switches from `LocalMarkdownWithGitHubTrackerFactory` to `LocalMarkdownTrackerFactory`. `LocalMarkdownWithGitHubTrackerFactory` keeps its behaviour, and gains a one-line code comment above the class saying it is unfinished: frozen until the grilling in `.tracker/backlog/github-tracker-steering.md`.

## Acceptance criteria

- [x] `bakefile.py` composes `LocalMarkdownTrackerFactory`; `bake mc sync` applied; `docs/agents/issue-tracker.md`, `steering.md` and `bake.lock` follow.
- [x] One-line comment on `LocalMarkdownWithGitHubTrackerFactory` marks it unfinished and names the backlog item.
- [x] Any dropped block text reported by sync accounted for in Comments.
- [x] `bake lint` passes and `bake mc sync` reports up to date.
- [x] Retro notes file written.

## Comments

- 2026-12-07 (implement): `bakefile.py` now composes `LocalMarkdownTrackerFactory`; `github_issues_repo` removed with it. `bake mc sync` rewrote `AGENTS.md` (Issue tracker pointer drops the "GitHub Issues on `wislertt/bakefile`" clause) and `docs/agents/issue-tracker.md` (title and intro drop "GitHub on request"; the managed "GitHub (only when the user asks)" section is gone); `bake.lock` hashes follow. `docs/agents/steering.md` unchanged. Sync reported no dropped block text: every removed line was managed. Second sync: up to date. `bake lint` 13 passed (3 not run); factory tests 104 passed.
- `.tracker/backlog/github-tracker-steering.md`, named by the new comment and the spec, does not exist yet on this branch.
