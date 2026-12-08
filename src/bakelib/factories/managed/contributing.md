# Contributing

## Read first

- Read `CODING_STANDARDS.md` before writing code or reviewing a diff.
- Read `GLOSSARY-MAP.md` and the glossaries it lists before naming something new.
- Read `docs/adr/` before changing a decision already made.

## Setup and checks

- Set up the repo: `bake setup-dev`.
- Quick check: `bake lint`.
- Slow check: `bake lint --slow`, then `bake test`.
- Update tools and dependencies: `bake update`.
- Every other command: `bake --help`.

{% hook workflow %}
{% hook tickets %}
## More to read

<!-- (editable) this repo's own docs: architecture, tests, maintainer procedures -->

{% editable repo %}
List here the docs only this repo has: its architecture, how to write tests, and the maintainer procedures in `docs/reference/`.
{% endeditable %}
