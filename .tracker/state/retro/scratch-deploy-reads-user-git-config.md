# A scratch `bake deploy` reads the user's git config

Label: Navigation
Seen: 2026-12-22
Seen: 2026-12-23

bake's git calls drop `GIT_CONFIG_GLOBAL` (`src/bakelib/utils/data_branch.py`), so a scratch deploy outside verify-bakefile's `env.sh` reads the user's signing and hook settings unless both `HOME` and `XDG_CONFIG_HOME` point into the scratch folder. Under a scratch `HOME`, `mise which` also fails with "not trusted" unless `MISE_STATE_DIR` is the real state folder. `tests/_docs/try-a-space.md` says neither.

Fix: one bullet under "In a scratch or downstream repo" in `tests/_docs/try-a-space.md`: point `HOME` and `XDG_CONFIG_HOME` into the scratch folder, and keep `MISE_STATE_DIR` on the real one.
