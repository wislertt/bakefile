<!-- (editable) this repo's own instructions, down to "Agent skills" -->

{% editable body %}
# AGENTS.md

Say what this repo is, what to read before working, and how to work in it.
{% endeditable %}

## Agent skills

{% hook ticket_tracker %}
### Domain docs

Multi-context: `GLOSSARY-MAP.md` lists this repo's own glossaries and the Shared glossary, which bake manages; add new terms to this repo's own glossary. See `docs/agents/domain.md`.

### Steering files

Read `CODING_STANDARDS.md` before writing code or reviewing a diff. For a retro (`/retro` or any retrospective), follow "Running a retro" in `docs/agents/steering.md` instead of a skill's default of reviewing the current session. After an Implement, Automated review or review-fix run, write Retro notes as `docs/agents/steering.md` says before you open a PR or resolve a ticket. Read that file too before editing a Steering file.
