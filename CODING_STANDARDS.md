<!-- managed by bakefile; run "bake mc blocks" to see what you may edit -->

# CODING_STANDARDS.md

Mechanical rules live in the automated checks (`bake lint --all-tiers`). This file holds the judgement calls.

## Docstrings

- Multi-line docstrings use NumPy format.

## Spaces: the seam rule

Every repo- or stack-dependent part of a Space is a named seam a repo reaches without copying. A repo that must copy a method, a template or a private name to change one thing ends up with a staging package. New and changed Spaces are reviewed against this rule.

## Comments

- A comment is one line and says why, not what. When unsure, leave it out.
- A review checks every comment the diff adds against `docs/agents/comments.md` and reports each one that fails.

## Prose

- One name per thing. One idea per sentence. Name the mechanism or the number.
- A review checks the prose the diff adds (docs, commit messages, PR bodies, tickets) against `docs/agents/prose.md` and reports each line that fails.
