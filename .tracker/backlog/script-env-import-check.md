# Cheaper script environment check before reinvocation

Status: needs-triage

Found on 2026-12-04 while timing `bake demo all -f`: each child bake (foreach, a stepped step that runs foreach) takes about 2.5s to start on a busy Mac, against about 0.7s per child on the CI runner.

## What happens now

A bake whose bakefile has inline metadata starts three Python processes, each importing bake:

1. The outer `bake` loads bake (about 0.4 to 1.0s locally).
2. `_find_or_create_standalone_python` (`src/bake/manage/find_python.py`) calls `_can_import`, which runs the script environment's Python with `import bake.cli.bake`, to catch a gutted environment that `uv python find --script` still reports. About 0.9s in a debug log.
3. The reinvoked bake loads bake again in the script environment and runs the command.

## The idea

Make step 2 cheaper, for example by checking that the module can be found (`importlib.util.find_spec("bake")`, which does not import it) or the package's files and metadata exist, instead of importing it. This removes about one bake import from every reinvoked run, not only in the demo.

## Tradeoff to decide

`find_spec` catches a missing package, but not an installed one that fails to import (a broken dependency). Today such an env is re-synced before the run; with the cheaper check, the reinvoked run would fail instead. Options: accept that, or re-sync and retry when the reinvoked process fails with an import error.
