# A scratch `bake deploy` reads the user's git config

Label: Navigation
Seen: 2026-12-22

Outside the verify skill's `env.sh`, a scratch `bake deploy` needs `XDG_CONFIG_HOME` in the scratch folder too: bake's git calls drop `GIT_CONFIG_GLOBAL` and read the user's signing and hook settings.
