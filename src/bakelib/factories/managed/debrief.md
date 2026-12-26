# Debrief

Every session that changes the repo writes one debrief before it reports its work done: an Implement, Automated review or review-fix run, a follow-up on a spec's branch, or a fix asked for in chat with no spec. It commits the debrief with its work; a run that may not commit leaves it uncommitted. A later retro reads it. A worker is the exception, below.

- Each line is `- **<Label>**: <fact>`: one fact about the repo, naming the file, path or command involved.
- Leave out labels with nothing to report, and write no file when nothing is left.
- A worker (a subagent a chat started) writes no debrief file: it ends its report with at most 3 lines in this format. The chat fixes each or copies it into its own debrief, and drops none silently.
- A COO session (a chat that runs workers) writes no review debrief. Its debrief also holds one `- **Set**: <n> tasks, <n> workers, <n> restarted at the context notice, <n> review rounds at most on one task` line, copied from the task notices. Its Slow lines name what no single worker sees: time with no worker running, several workers on one check, a brief too big, a question to the maintainer that a written rule answers.
- Debriefs are committed, so they hold facts about the repo only, nothing personal from the session.
- End with one `- **Read**: <files>` line naming the pointed files the run opened, when it opened any.

{% hook debrief_location %}
## Labels

Each label says what to report, or where the retro routes the fact.

{% hook labels %}
