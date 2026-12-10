# 02: Character budgets

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), `AGENTS.md` budget and `CODING_STANDARDS.md` (stories 16 to 19, 25, 26).

## What to build

`AGENTS.md` is limited to 6,000 characters, bake's text included, and `CODING_STANDARDS.md` to 12,000. Both limits are settings on `BaseFactory` (`pushed_char_limit`, `standards_char_limit`) that a repo's bakebook class can change. The steering lint step fails when a file is over its limit and names the file, its size and the limit. The line limit is removed, so the pushed file has one measure.

## Acceptance criteria

- [x] Main seam: a temp project whose `AGENTS.md` is over 6,000 characters fails `bake lint` with the file, size and limit in the message. The same for `CODING_STANDARDS.md` over 12,000.
- [x] A bakebook class that raises a limit passes with the same file.
- [x] A file of more than 80 short lines under the character limit passes.
- [x] bakefile's own files pass, and the doc's budget lines and principle 9 lose their "(planned)" marks.
- [x] Steering text that mentions the line limit is updated.

## Comments

- Implemented on `steering-files/02`. `BaseFactory.pushed_char_limit` (6,000) covers `AGENTS.md` and any map row with Load `pushed`; `BaseFactory.standards_char_limit` (12,000) covers `CODING_STANDARDS.md`. `pushed_line_limit` is removed.
- The message: `<file>: <size> characters, over the limit of <limit>; cut text or move it to a pointed doc, or raise <setting> in bakefile.py`.
- Sizes on bakefile at this commit: `AGENTS.md` 3,187 characters, `CODING_STANDARDS.md` 5,467.
- No managed template named the line limit, so `bake mc sync` changed nothing. The docs site page `docs/site/bakelib/factories.mdx` and the design doc were updated.
- Principle 9 carried no "(planned)" mark; the two budget lines lost theirs.
- Tests: `TestLintSteering` in `tests/unit/bakelib/factories/test_factory.py`.
