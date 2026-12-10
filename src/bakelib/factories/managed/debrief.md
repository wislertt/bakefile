# Debrief

Every Implement, Automated review and review-fix run writes one debrief and commits it with its work, before it opens a PR or resolves a ticket. A later retro reads it.

- Each line is `- **<Label>**: <fact>`: one fact about the repo, naming the file or path involved.
- At most ten lines, each at most 200 characters. Leave out labels with nothing to report, and write no file when nothing is left.
- Debriefs are committed, so they hold facts about the repo only, nothing personal from the session.
- End with one `- **Read**: <files>` line naming the pointed files the run opened, when it opened any. It does not count toward the limits.

{% hook debrief_location %}
## Labels

Each label names where the retro routes the fact.

{% hook labels %}
