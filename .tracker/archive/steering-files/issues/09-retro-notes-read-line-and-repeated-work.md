# 09: Retro notes: `Read` line and Repeated work label

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), The retro (stories 45, 46, 49, 50).

## What to build

Retro notes gain two things, described in the Factory design doc (`src/bakelib/factories/README.md`) under "The retro". A `Read` line lists the pointed files the run opened; it is not a label and routes nowhere. A new label, Repeated work, records steps a run did by hand that a command could do; its route is a bake command first, then a skill, then a doc behind a pointer. `docs/agents/steering.md` explains both, and the steering check accepts both in a notes file.

## Acceptance criteria

- [x] Main seam: sync writes the label list with Repeated work and the description of the `Read` line.
- [x] A notes file with a `Read` line and a Repeated work line passes the steering check; an unknown label still fails.
- [x] The Steering map's "Edit when" cells may name the new label.
- [x] The doc's marks for the label and the `Read` line are removed.

## Comments

- The `Read` line is `- **Read**: <files>`, at most one per file, outside the ten lines and the 200 characters; a second one fails the check.
- No bake row of the Steering map names Repeated work: its first route is a bake command, which is no Steering file. A test covers a repo row that names it.
- The design doc's "(planned)" on "Text nobody needs" moved to the two prune bullets, which ticket 10 builds. `docs/site/bakelib/factories.mdx` is left to ticket 12.
