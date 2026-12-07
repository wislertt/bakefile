# Steering files

A Steering file directs an agent's work in this repo: `AGENTS.md`, which every context loads, and the files it points to. Read this file before a retro or an edit to a Steering file.

## Maintenance rules

- `AGENTS.md` holds pointers: each line names a file and the case that should reach it.
- A mechanical rule becomes a check in the lint command; a judgement call goes in `CODING_STANDARDS.md`.
- Each meaning lives in one file; other files point to it.
- Write what the repo cannot show: the reason behind a choice, an unwritten convention, a gotcha. Configs, scripts and `--help` speak for themselves.
- State the behaviour you want; keep a prohibition for a hard guardrail.
- Whoever edits a Steering file prunes it: drop stale lines and lines the model follows by default.
- bake writes the managed parts: change them through `bakefile.py` or upstream in bakelib, and edit only the editable blocks by hand.
- Route each change through the Steering map below.
- The `writing-for-agents` skill, where installed, gives the reasoning behind these rules.

## Retro notes

Every Implement, Automated review and review-fix run writes one Retro notes file and commits it with its work, before it opens a PR or resolves a ticket. Each line is `- **<Label>**: <fact>`, one fact about the repo naming the file or path involved, at most ten lines of at most 200 characters. Leave out labels with nothing to report, and write no file when nothing is left. Notes are committed, so they hold facts about the repo only, nothing personal from the session.

{% hook retro_labels %}
{% hook notes_location %}
## Running a retro

{% hook retro_read %}
3. **Route**: match each finding to a row of the Steering map by its label, propose the edit, and present the proposals for the maintainer's approval. A rejected finding becomes an ADR only when it meets the ADR bar.
4. **Close**: apply the approved edits and delete every notes file read, accepted or rejected. When the maintainer asks for the commit, commit the archive moves, the edits and the deletions as one `chore(retro): …` naming what it consumed.

## Steering map

Load: pushed (in every context), pointed (reached through a pointer), skill (loaded with a skill) or check (run by the lint command). Read by: the task that needs the file. Edit when: the Retro notes labels that route to it.

{% hook rows %}
<!-- (editable) this repo's own rows -->

{% editable repo %}
| File        | Load    | Read by | Edit when                  |
| ----------- | ------- | ------- | -------------------------- |
| `README.md` | pointed | Explore | Navigation, Stale steering |
{% endeditable %}
