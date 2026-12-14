# `BAKE_LOG` needs a default level

Label: Tool economy
Seen: 2026-12-14
Missed: 0

`BAKE_LOG` (`src/bake/ui/logger/README.md`) needs a default level first (`warning,bake=debug`); `bake=debug` alone raises a `ValueError` after a long traceback.
