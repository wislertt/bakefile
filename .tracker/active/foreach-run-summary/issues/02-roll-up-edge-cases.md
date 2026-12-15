# 02: Roll-up edge cases: no file, failure outside a step, foreach inside a step

Status: ready-for-agent

**Blocked by:** 01

**What to build:** the roll-up never hides or invents a result. A SubBakebook that cannot hand over keeps its own summary, a SubBakebook that failed with no failed step reads as failed at the root, and a foreach run inside a step leaves the step's row as the one result.

- [ ] A missing or unreadable summary file (an older bake pinned in the SubBakebook's inline metadata, or a process that died first) adds nothing to the root summary; the SubBakebook's own output, with its own summary, is shown as today.
- [ ] A SubBakebook that exited non-zero with no failed step in its step results gets an error entry naming its path and exit code.
- [ ] Inside a step (`self._foreach(...)` from a stepped command), the SubBakebooks' entries and the failed-outside-a-step errors reach the run summary under their paths, but no tally line is added for their step results.
- [ ] A root that is itself handing its summary to a parent bake passes the gathered entries on.
- [ ] The hand-over section of the Bakebook README names `bake foreach` beside `bake update`.
- [ ] Unit tests with the existing `FakeRunner` in the MetaBakebook unit tests cover each case above, asserting on the root's summary, not on the file.
