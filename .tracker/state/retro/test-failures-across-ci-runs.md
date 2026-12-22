# No command lists one test's failures across CI runs

Label: Repeated work
Seen: 2026-12-21 (`2026-12-21-windows-object-race.md`)

Finding when a CI test first failed took a loop of `gh run view <id> --log-failed | grep` over every failed run since the feature landed.
