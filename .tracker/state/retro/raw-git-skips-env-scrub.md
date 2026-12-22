# Nothing stops a raw git call in the deploy-event code

Label: Automated checks
Seen: 2026-12-21 (`dora/debriefs/2026-12-21-16-follow-up.md`)

`run_git` in `src/bakelib/utils/data_branch.py` scrubs `GIT_DIR`, `GIT_SSH_COMMAND` and the rest; a new `ctx.run(["git", ...])` in `src/bakelib/spaces/deploy_events/` skips the scrub and no check fails.
