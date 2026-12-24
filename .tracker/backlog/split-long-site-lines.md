# Split the very long lines in the site docs

Status: needs-triage

Label: Tool economy. Sightings: 2026-12-23, 2026-12-23, 2026-12-24.

One `grep` over these pages prints whole paragraphs:

- `docs/site/bakelib/spaces.mdx`: lines 28, 216 and 217 are 2,300 to 2,600 characters each, and the `GitHubActionsSpace` settings are one long list item.
- `docs/site/bakelib/meta-bakebook.mdx`: long paragraphs.

Branch `beta/5/secrets` also edits `spaces.mdx`.
