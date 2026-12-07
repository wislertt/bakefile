# Comment and prose rules the Automated review can catch

Status: needs-triage

Raised on 2026-12-07 during factory-steering. The maintainer fixes comments and AI-sounding prose by hand after most runs.

## Problem

- The comment and dash rules live in the maintainer's private user rules. A factory runner or a fresh review agent does not load them, so the Automated review never applies them.
- The `/code-review` Standards axis reads `CODING_STANDARDS.md`. bakefile's file says nothing about comments beyond the NumPy docstring format, and nothing about prose.
- pstack's `no-comments` skill (Comment Sicko) and `unslop` skill hold good rules, but `no-comments` is a long fix workflow (subagent, architect step, approval prompts), and `unslop` is user-invoked only, so a review agent cannot call either.

## Proposal

- Mechanical rules become checks: ruff `ERA001` for commented-out code; a grep in `bake lint` for dashes and a short banned-word list in docs and Steering files.
- Judgement rules go in `CODING_STANDARDS.md`, a few lines each, not a copy of the skills:
    - Comments: one line, non-obvious why only. Keep-list from Comment Sicko: license headers, behaviour forced by a dependency, platform, vendor or protocol, public API doc comments, issue or RFC links for a constraint code cannot express. A surprise in our own code gets a rename or restructure, not a comment.
    - Prose (docs, Steering files, PR bodies, commits, tickets): the handful of `unslop` rules that matter most, with a pointer to the skill for the rest.
- The review-fix run applies the findings; no `no-comments` step in the factory.

## Open questions

- bakefile only (its `CODING_STANDARDS.md` body, after factory-steering ticket 05), or factory-wide (default stub or a managed section every Factory repo gets)?
- Which `unslop` rules make the short list, and which are mechanical enough for the check?
