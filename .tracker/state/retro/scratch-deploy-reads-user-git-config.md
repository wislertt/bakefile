# A scratch `bake deploy` reads the user's git config

Label: Navigation
Seen: 2026-12-22

bake's git calls drop `GIT_CONFIG_GLOBAL` (`src/bakelib/utils/data_branch.py`), so a scratch deploy outside verify-bakefile's `env.sh` reads the user's signing and hook settings unless both `HOME` and `XDG_CONFIG_HOME` point into the scratch folder. `tests/_docs/try-a-space.md` does not say so.
