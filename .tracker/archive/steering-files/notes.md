# Comment and prose rules the Automated review can catch

Status: needs-triage

Raised on 2026-12-07 during factory-steering. The maintainer fixes comments and AI-sounding prose by hand after most runs.

## Problem

- The comment and dash rules live in the maintainer's private user rules. A factory runner or a fresh review agent does not load them, so the Automated review never applies them.
- The `/code-review` Standards axis reads `CODING_STANDARDS.md`. bakefile's file says nothing about comments beyond the NumPy docstring format, and nothing about prose.
- pstack's `no-comments` skill (Comment Sicko) and `unslop` skill hold good rules, but `no-comments` is a long fix workflow (subagent, architect step, approval prompts), and `unslop` is user-invoked only, so a review agent cannot call either.

## Outcome

Decided on 2026-12-08. The design is in `src/bakelib/factories/README.md`, under `CODING_STANDARDS.md`.

- Factory-wide: the judgement rules for comments and prose are fixed text every Factory repo gets in `CODING_STANDARDS.md`.
- No check for dashes or a banned-word list in Markdown. Those are house rules, written in each repo's own block and applied by review.
- Commented-out code is checked by ruff `ERA001`, set in the Python Space's ruff config.
- The review-fix run applies the findings. The factory has no `no-comments` step.
