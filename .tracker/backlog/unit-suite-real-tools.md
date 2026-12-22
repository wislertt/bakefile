# The unit suite can reach the network and real tools

Status: needs-triage

Raised by the 2026-12-22 retro.

## Problem

`tests/README.md` says unit tests run nothing outside the test process, but no fixture refuses a network call: `no_real_platform_tools` refuses only a list of commands.

## Evidence

Four sightings from 2026-12-17 to 2026-12-20:

- `tests/unit/bake/manage/test_find_python.py` runs real `uv add`, `uv lock` and `uv sync`. `test_strip_matches_real_mise_list_keys` (`tests/unit/bakelib/spaces/base/test_base_space.py`) and `_mise_executable` in `src/bakelib/managed_content/testing.py` run real mise.
- Library `deploy` tests made real registry requests and 15-second sleeps until their fixtures replaced the lookup.
- Five tests in `test_base_space.py` failed once with `No such file or directory: 'mise'`.

## Proposal

1. An autouse fixture in `tests/unit/conftest.py` that fails a unit test on a non-loopback `socket.connect`. It does not see the network calls of a subprocess.
2. Move the real uv and mise tests to `tests/integration/`, or correct the line in `tests/README.md`.
