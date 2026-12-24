# No script builds the monorepo fixtures of verify-bakefile

Label: Repeated work
Seen: 2026-12-24
Seen: 2026-12-24

A drive of `.agents/skills/verify-bakefile/features/monorepo.md` builds `$RUN/mono` and `$RUN/ws` (about 10 files) by hand from the prose. A script beside `scripts/prepare` could do it.
