# AGENTS.md

{% editable intro %}
Say what this repo is in one to three sentences, with the fact a newcomer gets wrong.
{% endeditable %}

## Commands

- Quick automated checks (before you commit): `bake lint`.
- Automated checks (before you call the work done): `bake lint --all-tiers`, then `bake test`.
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
- **Domain docs**: multi-context. Read `docs/agents/domain.md` before exploring code or naming a thing.
- **Retro notes**: write them after every Implement, Automated review and review-fix run, before opening a PR or resolving a ticket. Read `docs/agents/steering.md` before writing them.
- **Retro**: read "Running a retro" in `docs/agents/steering.md` before a retro; it replaces a skill's own retro steps.
