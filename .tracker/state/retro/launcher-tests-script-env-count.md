# Launcher startup tests fail when the machine holds many script envs

Label: Automated checks
Seen: 2026-12-20 (`dora/debriefs/2026-12-20-follow-up.md`)
Seen: 2026-12-22 (`2026-12-22-stray-prune-by-age.md`)

Five tests of `tests/integration/startup/test_bake_launcher_startup.py` fail when the uv cache holds many `bakefile-*` script envs, since bake's warning lands in the output they compare. They pass with an empty `UV_CACHE_DIR` or `BAKE_SCRIPT_ENV_WARN_LIMIT=0`.
