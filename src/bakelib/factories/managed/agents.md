<!-- (editable) the title and what this repo is -->

{% editable intro %}
# Repo name

Say what this repo is in one to three sentences, with the fact a newcomer gets wrong.
{% endeditable %}

## Commands

- Quick check: `bake lint`.
- Slow check: `bake lint --slow`, then `bake test`.
- Read `CONTRIBUTING.md` before running any other command.

## Read before

- Read `CODING_STANDARDS.md` before writing code or reviewing a diff.
- Read `docs/agents/steering.md` before editing a Steering file.

<!-- (editable) this repo's pointers and rules -->

{% editable body %}
- Read `path` before case: one line for each doc only this repo has.

## Rules

- Write each rule as one line, verb first: the wanted behaviour, with the exact command where one exists.
{% endeditable %}

## Agent skills

{% hook ticket_tracker %}
- **Domain docs**: multi-context. Read `docs/agents/domain.md` before exploring code or naming a thing.
- **Retro notes**: write them after every Implement, Automated review and review-fix run, before opening a PR or resolving a ticket. Read `docs/agents/steering.md` before writing them.
- **Retro**: read "Running a retro" in `docs/agents/steering.md` before a retro; it replaces a skill's own retro steps.
