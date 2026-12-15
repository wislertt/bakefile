# 04: Error on a sub-Bakebook declared twice

Status: ready-for-agent

**Blocked by:** None (can start immediately)

**What to build:** a MetaBakebook whose `sub_bakebooks` reach the same SubBakebook through two entries with different `env` values fails with a clear message instead of silently running it once with the first entry's env.

- [ ] Two entries that reach the same SubBakebook with different `env` fail, naming the SubBakebook and both entries.
- [ ] Two entries that reach the same SubBakebook with the same `env` (overlapping globs such as `services/*` and `services/billing`) still merge into one run.
- [ ] The check runs before any SubBakebook starts.
- [ ] The unit test asserting that a SubBakebook declared twice runs once is replaced by tests for both cases.
- [ ] The MetaBakebook docs say what happens when two entries reach the same SubBakebook.
