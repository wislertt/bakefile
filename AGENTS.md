<!-- managed by bakefile; edit only the parts marked "editable" -->

<!-- (editable) the title and what this repo is -->

# AGENTS.md

**bakefile** is a Python task runner (Make/Justfile alternative) that uses OOP for task reuse, and manages tasks for any project type. Two CLIs: `bake` runs tasks from `bakefile.py`; `bakefile` manages bakefile.py files and their environments.

## Commands

- Quick check: `bake lint`.
- Slow check: `bake lint --slow`, then `bake test`.
- Read `CONTRIBUTING.md` before running any other command.

## Read before

- Read `CODING_STANDARDS.md` before writing code or reviewing a diff.
- Read `docs/agents/steering.md` before editing a Steering file.

<!-- (editable) this repo's pointers and rules -->

- Read `docs/reference/architecture.md` before changing how bake finds, loads or runs a `bakefile.py`.
- Read `src/bake/bakebook/README.md` before changing the Bakebook class, commands, env vars or context.
- Read `src/bake/ui/README.md` before printing with the `console` helpers.
- Read `src/bake/ui/logger/README.md` before changing logging config.
- Read `docs/reference/ci-caching.md` before writing a GitHub Actions cache step.
- Read "Rules for templates" in `docs/site/bakelib/managed-content.mdx` before writing or changing a managed-content template.
- Read `src/bakelib/factories/README.md` before changing a Factory or a file it manages.
- Read `tests/README.md` before writing tests or trying a Space with a real `bake` run.

## Working rules

- Run targeted tests (`uv run pytest <path>::<test> -v`) during development. The full suite takes about 80 seconds; the developer runs `bake test` before committing.
- Write no docstrings, not even placeholders; the developer adds them where needed.
- Do not commit automatically.
- When working from a task list, do exactly the task named (e.g. "1.1") and stop for review.

## Agent skills

- **Issue tracker**: markdown files in `.tracker/` (committed), not `.scratch/`. Read `docs/agents/issue-tracker.md` before reading or writing a spec or ticket.
- **Triage labels**: canonical names, unchanged. Read `docs/agents/triage-labels.md` before labelling a ticket.
- **Domain docs**: multi-context. Read `docs/agents/domain.md` before exploring code or naming a thing.
- **Retro notes**: write them after every Implement, Automated review and review-fix run, before opening a PR or resolving a ticket. Read `docs/agents/steering.md` before writing them.
- **Retro**: read "Running a retro" in `docs/agents/steering.md` before a retro; it replaces a skill's own retro steps.
