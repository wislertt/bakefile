# The retro has no place to record a declined finding

Label: Stale steering
Seen: 2026-12-22

"Running a retro" in `docs/agents/steering.md` deletes the watch of a finding declined at 3 or more sightings, and an ADR needs the three-part test. The declined SonarCloud finding (SonarCloud results show only on the pull request) is named only in the git log, so its next sighting starts a new watch.
