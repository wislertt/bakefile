# Debrief

Every Implement, Automated review and review-fix run writes one debrief and commits it with its work, before it opens a PR or resolves a ticket. So does a follow-up session: one that changes code on a spec's branch outside those runs, such as fixes a maintainer asks for in chat. A later retro reads it.

- Each line is `- **<Label>**: <fact>`: one fact about the repo, naming the file or path involved.
- Leave out labels with nothing to report, and write no file when nothing is left.
- Debriefs are committed, so they hold facts about the repo only, nothing personal from the session.
- End with one `- **Read**: <files>` line naming the pointed files the run opened, when it opened any.

{% hook debrief_location %}
## Labels

Each label names where the retro routes the fact.

{% hook labels %}
