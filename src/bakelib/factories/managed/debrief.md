# Debrief

Every session that changes the repo writes one debrief before it reports its work done: an Implement, Automated review or review-fix run, a follow-up on a spec's branch, or a fix asked for in chat with no spec. It commits the debrief with its work; a run that may not commit leaves it uncommitted. A later retro reads it.

- Each line is `- **<Label>**: <fact>`: one fact about the repo, naming the file or path involved.
- Leave out labels with nothing to report, and write no file when nothing is left.
- A COO session (a chat that runs workers) writes no review debrief.
- Debriefs are committed, so they hold facts about the repo only, nothing personal from the session.
- End with one `- **Read**: <files>` line naming the pointed files the run opened, when it opened any.

{% hook debrief_location %}
## Labels

Each label names where the retro routes the fact.

{% hook labels %}
