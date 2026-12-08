# CODING_STANDARDS.md

Mechanical rules live in the lint command (`bake lint`). This file holds the judgement calls.

<!-- (editable) this repo's own standards, down to "Comments" -->

{% editable body %}
Write here the judgement calls a review applies: each as the rule, one line of reason, and a bad and good pair where one helps.
{% endeditable %}

## Comments

- A comment says why, not what.
- The comments worth keeping: a license header, behaviour forced by a dependency, platform, vendor or protocol, a doc comment on a public API, a link to an issue or RFC for a constraint the code cannot express.
- A surprise in the repo's own code gets a rename or a restructure, not a comment.
- No comment tells the story of the change or of the session that made it.

## Prose

For docs, commit messages, PR bodies and tickets:

- One name per thing.
- Name the mechanism or the number.
- One idea per sentence.
- Write for a reader who has not seen the session.

## Steering files

A diff that changes a Steering file is reviewed against `docs/agents/steering.md`.
