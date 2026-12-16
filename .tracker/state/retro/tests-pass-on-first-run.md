# Tests that pass on their first run

Label: Coding standards
Seen: 2026-12-15
Missed: 0

In ticket 01 of `github-settings`, the code for `GitHubLabel` and the later sync behaviours was written a step ahead of its tests, so those tests passed on their first run. The run then broke the deduping and sorting on purpose, and their tests failed. The source is the run's final report, since its debrief does not mention this. No known bug came from it.
