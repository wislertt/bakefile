# 01: Show why a bakebook failed to load

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), "Loading" and "Load errors".

## What to build

When the module defines the bakebook name but constructing the bakebook raises, bake prints the exception message at default verbosity and exits non-zero, instead of "Bakebook '<name>' not found in '<file>'". A name the module truly does not define keeps the "not found" message. Later tickets rely on this so a Factory's slot errors reach the user without `-vvv`.

## Acceptance criteria

- [x] A bakebook whose constructor raises `ValueError("boom")` shows `boom` on `bake --help` and on a command, exit code non-zero, no `-v` needed.
- [x] A missing bakebook name still says "not found".
- [x] CLI tests (bake loading a `bakefile.py` from a directory) cover both cases.
- [x] Live: a scratch directory with a `bakefile.py` whose bakebook raises in `__init__`; `bake tools` prints the message and exits 1. Output pasted in Comments.
- [x] Perf: `bake bench-startup` help scenario, trunk first then this branch; fail on a median regression above 5%. Numbers in Comments.

## Comments

### Implementation (factory-01)

- `BakefileObject.get_bakebook` (`src/bake/cli/common/obj.py`): a `BakebookError` with a cause (the bakefile raised while loading, such as the bakebook's constructor) is now printed and exits 1 even when the bakebook is optional (`bake`, `bake --help`). A `BakebookError` without a cause (the name is missing) keeps the quiet path and the "not found" warning on help, and `No '<name>' found in` on a command.
- `bake --version` stays exempt (`allow_load_error=is_version_requested()` in `src/bake/cli/bake/main.py`), so a broken bakefile never breaks `--version`. Not asked by the ticket; added because the first cut made `--version` exit 1.
- The message is shown the way command runs already showed it: a Rich traceback ending in `ValueError: boom` (only `ValidationError`, `BakebookError` and import errors get the one-line form). Later tickets may want a one-line form for slot errors.
- Tests: `tests/unit/bake/cli/bake/test_load_errors.py` (constructor raises on `--help` and on a command, `--version` still exits 0, missing name says not found on both paths).

### Live

Scratch dir with `bakebook = Raising()` whose `__init__` raises `ValueError("boom")`:

```
$ bake -C .scratch-f01 tools
╭───────────────────── Traceback (most recent call last) ──────────────────────╮
│ ...                                                                          │
│ ❱  9 bakebook = Raising()                                                    │
│ ...                                                                          │
│ ❱  6 │   │   raise ValueError("boom")                                        │
╰──────────────────────────────────────────────────────────────────────────────╯
ValueError: boom
exit=1
$ bake -C .scratch-f01 --help     -> same traceback, ValueError: boom, exit=1
$ bake -C .scratch-f01 --version  -> bake 0.0.0 ..., exit=0
```

### Perf

`bake bench-startup -s help -a ref:factory -b checkout` (15 interleaved rounds, trunk is build A):

```
phase (ms)                      |    ref-62a82b6f7724 |            checkout
                                |  median   p10   p90 |  median   p10   p90
total                           |     550   413  1089 |     543   384   801
```

Median total 550 ms trunk, 543 ms branch (-1.3%): no regression above 5%.
