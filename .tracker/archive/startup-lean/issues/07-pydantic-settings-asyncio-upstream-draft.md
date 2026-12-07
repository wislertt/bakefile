# 07: Draft the pydantic-settings `asyncio` issue and PR

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), "Upstream".

## What to build

Drafts only; nothing is sent upstream. pydantic-settings imports `asyncio` at the top of its main module and uses it only to run `async def` CLI commands. Draft an issue with paired measurements of a plain `import pydantic_settings` before and after, and a minimal PR that moves the import into the branch that runs async commands, with a test that importing the package does not load `asyncio`. The PR branch goes to the maintainer's fork when the maintainer says so. Once an upstream release carries the fix, a follow-up commit raises bake's pydantic-settings floor and adds `asyncio` to the blocklists.

## Acceptance criteria

- [x] Issue text drafted in the comments, in the maintainer's plain voice, no AI attribution, naming no other issue or PR.
- [x] Patch drafted and checked against pydantic-settings' own test suite locally; note whether the open PR touching the same async block conflicts.
- [x] Measured saving (paired runs) in the draft (review measured about 15ms).
- [x] Nothing pushed, opened or commented anywhere until the maintainer asks.

## Comments

### 2026-12-06: drafts ready for review

Nothing is pushed, opened or commented anywhere. The floor bump and the `asyncio` blocklist entries stay a follow-up for after an upstream release, as above.

**Local clone and branch.** `/tmp/startup-lean-pydantic-settings/`, branch `lazy-asyncio-import`, one local commit `d64be52` ("Import asyncio only when running an async CLI command") on upstream `main` at `d12539f`. No remote other than `origin` (upstream, fetch only). `/tmp` does not survive a reboot; re-apply the diff below if it is gone. When you say so, it goes to your fork first.

#### Issue text (draft)

> **Title:** `import pydantic_settings` loads asyncio even when no async CLI command runs
>
> `pydantic_settings/main.py` imports `asyncio` at module level, but the only use is in `CliApp._run_cli_cmd`, to run an `async def` CLI command. So every `import pydantic_settings` pays for importing `asyncio`, including apps that never use the CLI.
>
> On my machine (macOS arm64, Python 3.15.2, pydantic 2.14.4, pydantic-settings main), a plain `import pydantic_settings` loads 297 modules today and 249 with the import moved into the async branch. `-X importtime` shows `asyncio` as one of the larger subtrees under `pydantic_settings`.
>
> Timing, paired runs of `python -c "import pydantic_settings"` (before and after alternated, 100 runs each): before median 128.5 ms, after median 115.1 ms, median paired saving 14.3 ms; after was faster in 94 of 100 pairs.
>
> I'd like to send a small PR that moves `import asyncio` into the branch that runs async commands, with a test that importing the package does not load `asyncio`. Happy to adjust if you'd rather handle it differently.

Timing filled in on 2026-12-07 from a rerun of `paired.py` (100 pairs, load average 4.4 to 5.1 on 8 cores, run from `/tmp` so the clone's working directory does not shadow `PYTHONPATH`). It matches the review's earlier quiet measurement of about 15ms.

#### Patch (local commit `d64be52`)

Commit message, plain voice, no attribution:

```text
Import asyncio only when running an async CLI command

asyncio was imported at the top of pydantic_settings.main but is only
used to run async def CLI commands. Moving the import into that branch
keeps it off a plain import pydantic_settings.
```

```diff
diff --git a/pydantic_settings/main.py b/pydantic_settings/main.py
index bf5b0e7..c912971 100644
--- a/pydantic_settings/main.py
+++ b/pydantic_settings/main.py
@@ -1,6 +1,5 @@
 from __future__ import annotations as _annotations

-import asyncio
 import inspect
 import re
 import threading
@@ -841,6 +840,8 @@ class CliApp:

         # If the method is asynchronous, we handle its execution based on the current event loop status.
         if inspect.iscoroutinefunction(command):
+            import asyncio
+
             # For asynchronous methods, we have two execution scenarios:
             # 1. If no event loop is running in the current thread, run the coroutine directly with asyncio.run().
             # 2. If an event loop is already running in the current thread, run the coroutine in a separate thread to avoid conflicts.
diff --git a/tests/test_settings.py b/tests/test_settings.py
index 221269d..68a4e65 100644
--- a/tests/test_settings.py
+++ b/tests/test_settings.py
@@ -5,6 +5,7 @@ import logging
 import os
 import pathlib
 import re
+import subprocess
 import sys
 import threading
 import time
@@ -6583,3 +6584,9 @@ def test_debug_secret_file_resolution(env, caplog, tmp_path):
     messages = [r.getMessage() for r in caplog.records]
     assert any(f'Loading secret file: {(tmp_path / "name").resolve()}' == m for m in messages)
     assert any('Secret file not found, skipping' in m and 'missing' in m for m in messages)
+
+
+def test_import_does_not_load_asyncio():
+    code = 'import sys, pydantic_settings; print("asyncio" in sys.modules)'
+    result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=True)
+    assert result.stdout.strip() == 'False'
```

The test runs in a subprocess because pytest itself has `asyncio` loaded.

#### Test results (in the clone, `uv sync --all-extras --all-groups`, Python 3.15.2)

- Red first: `test_import_does_not_load_asyncio` failed on `main`, passed after the import move.
- `make lint` (ruff check and format): clean. `make mypy`: no issues in 22 source files.
- Full suite `uv run pytest -p no:randomly`: 1560 passed, 5 skipped (47.8s). The existing async CLI command tests in `tests/test_source_cli.py` pass, so both paths (no running loop, and a running loop through the thread) still find `asyncio`.

#### Conflict note

The open PR that edits the same async block (head `fix/cli-async-base-exceptions`, "Fix propagation of async CLI base exceptions", GitHub reports it mergeable) changes `exception_container`'s annotation and `except Exception` to `except BaseException` inside the running-loop branch, plus tests in `tests/test_source_cli.py`. Its hunks do not overlap ours: cherry-picking `d64be52` onto that PR's head applied cleanly, with no conflict. Whichever lands second may still want a rebase for the shifted line numbers, nothing more. Do not name that PR in the issue or PR text.

#### Measured saving

Before is a copy of `pydantic_settings/` from upstream `main`, after is the branch; same venv, chosen by `PYTHONPATH` (checked through `pydantic_settings.__file__`), runs alternated in pairs. Scripts: `/tmp/startup-lean-measure/paired.py`, `/tmp/startup-lean-measure/importtime.py`.

- Modules loaded by `import pydantic_settings`: 297 before, 249 after (48 fewer; `asyncio` in `sys.modules`: True before, False after). This does not depend on load.
- Paired wall time, 60 pairs, load average 25 to 34: before median 631ms, after 442ms, median paired saving 104ms, after faster in 37/60.
- Paired wall time, 100 pairs, load average rising from 34 to 109: before median 1025ms, after 898ms, median paired saving 110ms, after faster in 59/100.
- `-X importtime`, cumulative `asyncio` under the before tree, 30 runs: median 140ms, minimum 40ms.

Other agents were running test suites throughout, so every timing is inflated several times over and too noisy to quote: a quiet machine runs a bare `import pydantic_settings` in well under 100ms. The direction holds (after is faster, 48 fewer modules). The ms figure in the issue should come from a quiet rerun of `paired.py`; the review's quiet figure was about 15ms.
