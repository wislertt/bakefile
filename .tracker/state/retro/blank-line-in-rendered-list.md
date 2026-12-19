# Nothing checks a rendered template for a blank line inside a list

Label: Automated checks
Seen: 2026-12-15

A blank line between `{% hook shared_pointers %}` and `{% editable pointers %}` in `src/bakelib/factories/managed/agents.md` split the "Read before" list of every synced `AGENTS.md`; the `.expected` snapshots recorded it and the formatter keeps it. The run checked every file in `bake.lock` by hand with an inline script.
