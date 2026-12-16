# Tests that pass on their first run

Label: Coding standards
Seen: 2026-12-15
Missed: 0

In ticket 01 of `github-settings`, some tests were written after the code they cover, so they passed on their first run. The source is line 433 of the implementer's transcript, `agent-a78dfb04b213b6e8c.jsonl` (session `40a4e681-f250-4a28-afb2-79dc4b4bc28f`, in its `subagents/` folder): "for `GitHubLabel` and the later sync behaviours I wrote the code a step ahead of the tests, so those tests passed on first run. To check they can fail, I broke the deduping and sorting on purpose, and those tests did fail." The ticket's debrief does not mention it.
