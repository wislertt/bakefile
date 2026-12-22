# Ctrl-C tests fail when pytest runs as a background shell job

Label: Automated checks
Seen: 2026-12-22 (`dora/debriefs/2026-12-22-follow-up.md`)

Five Ctrl-C tests under `tests/unit/bake/ui/run/` and `tests/unit/bakelib/spaces/base/` failed when pytest ran as a shell job started with `&`, and passed in the foreground. Likely cause, not confirmed: such a job ignores SIGINT.
