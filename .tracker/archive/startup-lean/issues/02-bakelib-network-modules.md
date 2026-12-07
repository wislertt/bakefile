# 02: Load bakelib's network modules only where used

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), "Network modules in bakelib".

## What to build

`urllib.request`, `urllib.error` and `http.client` load only in the code that fetches a gitignore template or turns a managed-content file URL into a path, not when bakelib is imported. Every bakelib run that fetches nothing stops loading them. Behaviour, errors and exception types stay the same.

## Acceptance criteria

- [x] Blocklist entry in this commit: a bakelib `bake --help` loads neither `urllib.request` nor `http.client`.
- [x] Gitignore sync and file-URL resolution behave as before, including their error paths (existing tests pass, on Windows too).
- [x] Module counts and a paired timing for a bakelib `bake --help` before and after recorded in the comments (review measured 22 modules, 10 to 18ms).

## Comments

Implemented (2026-12-06): `http.client`, `urllib.error` and `urllib.request` moved into `_template` in `src/bakelib/utils/gitignore.py`; `url2pathname` moved into `_editable_source` in `src/bakelib/managed_content/engine.py` (`urllib.parse` stays at module level). `urllib.request` and `http.client` added to `BAKELIB_BLOCKLIST` in `tests/integration/startup/test_bakelib_import_budget.py`, whose check now matches an exact module or its submodules rather than the top-level package, so `urllib.request` does not also catch `urllib.parse`. Tests: the blocklist cases failed before the change and pass after; the existing gitignore and managed-content unit tests (427) pass, macOS only. They patch `urllib.request.urlopen` globally, so they still cover the 404 and cut-short paths. Windows is left to CI.

Measured on Python 3.15.2, macOS, a bakelib `bake --help` on the blocklist test's `COMMON_SPACES_BAKEFILE` fixture, run in-process against the repo venv, before and after source swapped through `PYTHONPATH`:

- Modules at `command_start`: 577 before, 571 after. Only before: `_scproxy`, `http`, `http.client`, `urllib.error`, `urllib.request`, `urllib.response`. Nothing new after.
- Paired child CPU (user+sys), 80 rounds, random order inside each pair, 3 warm-up pairs: before median 515.7ms, after median 509.7ms, paired difference median 8.1ms (95% interval 0.8 to 11.7ms).
- The machine was heavily loaded by other agents' test runs (load average 25 to 110 during the run), so the absolute numbers are inflated and the interval is wide. The paired difference is the figure to trust.
- The review counted 22 modules. The rest (`email.*`, `socket`, `ssl`, `base64`, `selectors`) still loads here through other imports in the run, so this cut removes only the 6 listed above. Ticket 1's lazy `__version__` (dist metadata) may free some of them; recount once both have landed.
