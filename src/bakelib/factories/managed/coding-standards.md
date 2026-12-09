# CODING_STANDARDS.md

Mechanical rules live in the automated checks (`bake lint --all-tiers`). This file holds the judgement calls.

{% editable body %}
Write here the judgement calls a review applies: each as the rule, one line of reason, and a bad and good pair where one helps.
{% endeditable %}

## Comments

- A comment is one line and says why, not what. When unsure, leave it out.
- A review checks every comment the diff adds against `docs/agents/comments.md` and reports each one that fails.

## Prose

- One name per thing. One idea per sentence. Name the mechanism or the number.
- A review checks the prose the diff adds (docs, commit messages, PR bodies, tickets) against `docs/agents/prose.md` and reports each line that fails.
