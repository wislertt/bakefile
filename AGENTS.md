<!-- managed by bakefile; run `bake mc view <path>` to see what you may edit -->

# AGENTS.md

**bakefile** is a Python task runner (Make/Justfile alternative) that uses OOP for task reuse, and manages tasks for any project type. Two CLIs: `bake` runs tasks from `bakefile.py`; `bakefile` manages bakefile.py files and their environments.

## Commands

- Quick automated checks (before you commit): `bake lint`.
- Automated checks (before you open a pull request): `bake test`. A new worktree needs `bake setup-dev` first. Leave `bake lint --all-tiers` to the pull request's CI. Run it locally only to reproduce a CI failure or when CI does not run it.
- Read `CONTRIBUTING.md` before running any other command.

## Read before

- Read `CODING_STANDARDS.md` before writing code or reviewing a diff.
- Read `docs/agents/steering.md` before editing a Steering file.
- Read `docs/reference/design-principles.md` before grilling, writing a spec, or choosing an approach for a feature or bug fix.
- Read "Gates" in `.agents/skills/verify-bakefile/SKILL.md` before changing a feature that has a page in `.agents/skills/verify-bakefile/features/`: the same PR updates the page.
- Read `docs/reference/architecture.md` before changing how bake finds, loads or runs a `bakefile.py`.
- Read `docs/reference/ci-caching.md` before writing a GitHub Actions cache step.
- Read "Rules for templates" in `docs/site/bakelib/managed-content.mdx` before writing or changing a managed-content template.
- Read `src/bake/bakebook/README.md` before changing the Bakebook class, commands, env vars or context.
- Read `src/bake/ui/README.md` before printing with the `console` helpers.
- Read `src/bake/ui/logger/README.md` before changing logging config.
- Read `src/bake/ui/run/README.md` before changing `run()`.
- Read `src/bakelib/factories/README.md` before changing a Factory or a file it manages.
- Read `src/bakelib/managed_content/README.md` before changing managed content, `bake.lock` or sync.
- Read `src/bakelib/spaces/README.md` before changing a Space or a lint step.
- Read `tests/README.md` before writing tests or trying a Space with a real `bake` run.

## Rules

- During work, run only the targeted tests for what you changed: `uv run pytest <path>::<test> -v`.
- Write no docstrings, not even placeholders; the developer adds them where needed.
- Do not commit automatically.
- When working from a task list, do exactly the task named (e.g. "1.1") and stop for review.

## Agent skills

- **Issue tracker**: new specs and tickets go in agent-home, the maintainer's private repo. Read `docs/agents/issue-tracker.md` before reading or writing a spec or ticket.
- **Triage labels**: canonical names, unchanged. Read `docs/agents/triage-labels.md` before labelling a ticket.
- **Domain docs**: multi-context. Read `docs/agents/domain.md` before naming a new class, command, option or step, or exploring code.
- **Debrief**: every session that changes the repo writes one before it reports its work done, unless it has no fact to report. Read `docs/agents/debrief.md` before writing it.
- **Retro**: read "Running a retro" in `docs/agents/steering.md` before acting on "run retro", and follow it. When the `retro` skill is installed, first open its skill file and do its step 1 (load `writing-for-agents`). "Running a retro" replaces its steps 2 to 4. Without the skill, follow "Running a retro" alone.
