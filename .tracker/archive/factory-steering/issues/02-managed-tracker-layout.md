# 02: Managed `.tracker/` layout and bakefile's migration

Status: resolved
Blocked by: 01

Spec: [../spec.md](../spec.md), user stories 37 to 45, 47 to 50 (tracker files) and 60; "`.tracker/` layout and tracker variant", "Editable blocks".

## What to build

The local-markdown ticket tracker variant's managed text describes the new layout: `backlog/` (an `.md` file, or a folder with `notes.md`), `active/<slug>/` (spec or map, `issues/`, optional `notes.md`, `research/`, `poc/`, `retro/`), `archive/<slug>/` and single notes files in `archive/`, gitignored `.scratch/`; retro moves completed specs to `archive/`; backlog promotion (big: grill then spec, seed absorbed, only what the spec still needs moves; small: do it and delete); and the skill mapping from `.scratch/` to `.tracker/active/`. The old "delete when done" and "seed deleted" rules go.

The issue-tracker title, intro and conventions and the triage labels table become managed; "PRs as a request surface" becomes a boolean bakefile value on the tracker variant (default false); the trailing "this repo's own notes" blocks go from the issue-tracker and triage-labels files. bakefile moves `.tracker/factory/` to `.tracker/active/factory/` and checks `archive/` against the new shape.

## Acceptance criteria

- [x] Main seam: `mc sync` writes the new issue-tracker and triage-labels text for both variants; the GitHub variant keeps its GitHub sections and repo slug; the request-surface value renders `yes` and `no`; re-sync is idempotent.
- [x] Template suite: expected files and block snapshots updated for both variants.
- [x] bakefile: `bake mc sync --force` applied, `.tracker/` migrated, links to the moved spec fixed, `bake lint` passes.
- [x] Dropped bakefile block text, if any, reported by ticket 01's behaviour and accounted for in Comments.

## Comments

- 2026-12-07: Built.
    - `docs/agents/issue-tracker.md` has no editable block left: the title and intro come in at a template hook `intro` from `_get_issue_tracker_intro()` (local and GitHub texts), the conventions describe `backlog/`, `active/<slug>/`, `archive/<slug>/` and `.scratch/`, backlog promotion and the `.scratch/` to `.tracker/active/` mapping; the trailing `repo` block is gone. `triage-labels.md` loses its `labels` and `repo` blocks and the "edit the column" line.
    - "PRs as a request surface" is the bakefile value `prs_as_requests` on `LocalMarkdownWithGitHubTrackerFactory` (`ClassVar[bool] = False`), rendered `yes` or `no`. The local-only variant has no GitHub text, so it has no flag.
    - Tests: `TestTrackerLayout` in `tests/unit/bakelib/factories/test_factory.py` (layout text for both variants, old rules and editable blocks gone, `yes`/`no`, idempotent GitHub re-sync); old takeover tests updated. Template suite: `local-markdown-issue-tracker.md@LocalMarkdownTrackerFactory` expected files replace the plain ones (the template now always gets an insert). `uv run pytest tests/unit/bakelib/factories tests/unit/bakelib/managed_content tests/unit/bakelib/test_init.py`: 392 passed. Site docs: `docs/site/bakelib/factories.mdx` tracker sections.
    - bakefile: `uv run bake mc sync --force` printed `✓ docs/agents/issue-tracker.md: written` and `✓ docs/agents/triage-labels.md: written`, no dropped block text (bakefile's `bake.lock` held no edits for either file, so every dropped block was at its default). `.tracker/factory/` moved to `.tracker/active/factory/`; its two `docs/adr/` links gained a `../`; this spec's pointer to it fixed. `archive/` check: `startup/baseline.md` (measurements) moved to `startup/research/baseline.md` with its four references fixed; `startup-lean/` already fits; tickets all have `Status:` lines and `NN-<slug>.md` names. `backlog/` unchanged. `uv run bake lint`: 12 passed.
    - For ticket 03: the top level is now exactly `active`, `archive`, `backlog` (`.scratch` gitignored, absent here). `archive/startup/spec.md` still says `Status: ready-for-agent` though every ticket is resolved; the check reads ticket `Status:` lines, not spec ones.
    - For ticket 06: `docs/agents/issue-tracker.md` backticks placeholder paths (`.tracker/active/<slug>/`, `.tracker/backlog/<slug>/notes.md`), gitignored ones (`.tracker/.scratch/`, `.scratch/research/`) and a bare sibling name (`triage-labels.md`); the dead-path check must skip `<...>` placeholders and gitignored paths, and resolve or skip bare names.
