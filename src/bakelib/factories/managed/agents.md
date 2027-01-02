# AGENTS.md

{% editable intro %}
Say what this repo is in one to three sentences, with the fact a newcomer gets wrong.
{% endeditable %}

## Commands

- Quick automated checks (before you commit): `bake lint`.
- Automated checks (before you open a pull request): `bake test`. A new worktree needs `bake setup-dev` first. Leave `bake lint --all-tiers` to the pull request's CI. Run it locally only to reproduce a CI failure or when CI does not run it.
- Read `CONTRIBUTING.md` before running any other command.

## Read before

- Read `CODING_STANDARDS.md` before writing code or reviewing a diff.
- Read `docs/agents/steering.md` before editing a Steering file.
{% hook shared_pointers %}
{% editable pointers %}
- Read `path` before case: one line for each doc only this repo has.
{% endeditable %}

## Rules

{% hook shared_rules %}
{% editable rules %}
- Write each rule as one line, verb first: the wanted behaviour, with the exact command where one exists.
{% endeditable %}

## Agent skills

{% hook skills %}
- **Domain docs**: multi-context. Read `docs/agents/domain.md` before naming a new class, command, option or step, or exploring code.
- **Debrief**: every session that changes the repo writes one before it reports its work done, unless it has no fact to report. Read `docs/agents/debrief.md` before writing it.
- **Retro**: read "Running a retro" in `docs/agents/steering.md` before acting on "run retro", and follow it. When the `retro` skill is installed, first open its skill file and do its step 1 (load `writing-for-agents`). "Running a retro" replaces its steps 2 to 4. Without the skill, follow "Running a retro" alone.
