# 01: `_foreach` step, and bakefile's own Bakebook becomes a MetaBakebook

Status: resolved

Blocked by: None (can start immediately)

Spec: [dogfood MetaBakebook and a modern batch display](../spec.md), stories 1 to 11 and 51.

**What to build:** `bake foreach <command>` runs a command in every example of this repo, and `bake update` updates the examples through a new `_foreach` step of `MetaBakebook`, with no second copy of the foreach logic in bakefile's own Bakebook.

- [x] First, before any code: run an example the way `MetaBakebook` would (no `.venv/bin` of the example on `PATH`) and compare with today's run, which prepends it. Record what was found under Comments. If the SubBakebook picks up the wrong tools, fix it in `MetaBakebook`, not in bakefile's Bakebook
- [x] `MetaBakebook` has a protected step `_foreach(args, *, include=None, exclude=None, concurrency=None, keep_going=False)` that does what the `foreach` command does today, including the dry run and the default concurrency of the class
- [x] The `foreach` command only forwards its options to `_foreach`; its flags and behaviour are unchanged and the existing tests pass untouched
- [x] A unit test at the composed-Bakebook seam (runners faked) calls `_foreach` from another command of a test Bakebook
- [x] bakefile's own Bakebook has `MetaBakebook` among its bases and declares `examples/*` as its SubBakebooks
- [x] `bake update` updates the examples with `_foreach(["update", "-ff"], keep_going=True)`: every example is tried and the run exits 1 if any failed. The helper that built the example tasks, and the imports only it used, are deleted
- [x] `bake foreach --dry-run update -ff`, `bake foreach update -ff` and `bake update` run for real, with the output pasted under Comments
- [x] The `MetaBakebook` page of the docs site shows `_foreach` used from a command

## Comments

### PATH check (before any code)

Compared each example run the `MetaBakebook` way (`bake -C examples/<ex> ...` from the root, `VIRTUAL_ENV=""`, PATH untouched) with the old way (`cd examples/<ex>`, `.venv/bin` of the example prepended), dry run (`bake -n`) of `update -ff`, `lint`, `test`, `setup-dev`:

- The commands are the same, except one line: `bake --chdir examples/python-package post-update` vs `bake post-update`.
- bakelib Spaces run Python tools as `uv run <tool>`, which picks the example's project env whatever PATH says. The bare tools (`pre-commit`, `oxfmt`, `brew`, `mise`, `bake`) come from mise. Without the prepend, `bake` resolves to the mise `bake` instead of `examples/python-package/.venv/bin/bake`, but bake reinvokes itself under the example's detected Python, so the same bakefile code runs. `pre-commit` is 4.7.0 in both.
- So no example picks up the wrong tools without `.venv/bin` on PATH, and `MetaBakebook` needs no PATH prepend. A user bakefile that runs a bare `pytest` or `python` would get whatever is on PATH, but that is also what `bake -C <dir> ...` by hand gives, so I left it alone.

**Gap found by the real run, not by the dry run:** the first real `bake foreach update -ff` failed in `examples/python-package` with `❌ ERROR Directory not found: examples/python-package`. `BaseSpace.update` ends with `bake --chdir <chdir> post-update`, built by `_CoreSpace._bake_command` from the raw `-C` value. bake has already moved into the bakefile's folder by then, so a relative `-C` points nowhere. The same failure happens for `bake -C examples/python-package update` typed by hand. Fixed at the root, in `_bake_command`: it passes `obj.start_dir` (invocation dir / chdir, so absolute) instead. Commit `fix(bakelib): pass an absolute --chdir to nested bake commands`. The old hand-rolled version never hit this because it ran plain `bake update -ff` with `cwd` set.

### Note on the dry-run spelling

`bake foreach --dry-run update -ff` is rejected (`No such option: --dry-run`): `--dry-run`/`-n` is an option of `bake` itself, not of a command. Ran `bake --dry-run foreach update -ff` instead.

### `bake --dry-run foreach update -ff`

```
[START] Running examples/python-package...
❯ bake -C examples/python-package update -ff
[START] Running examples/simple...
❯ bake -C examples/simple update -ff
exit=0
```

### `bake foreach update -ff` (piped, after the fix)

```
[START] Running examples/python-package...
❯ bake -C examples/python-package update -ff
[START] Running examples/simple...
❯ bake -C examples/simple update -ff
✅ [SUCCESS] [1/2] examples/simple
✅ [SUCCESS] [2/2] examples/python-package
======================================================================
Summary: 2 passed
----------------------------------------------------------------------
✅ [SUCCESS] examples/python-package
✅ [SUCCESS] examples/simple
======================================================================
exit=0
```

On a terminal (run under `script`, ANSI stripped) the output is the same lines in colour.

### `bake update` (piped, tail from the examples step; everything above it is the unchanged root update)

```
❯ uv lock
[2mResolved [1m74 packages[0m [2min 37ms[0m[0m
[START] Running examples/python-package...
❯ bake -C examples/python-package update -ff
[START] Running examples/simple...
❯ bake -C examples/simple update -ff
✅ [SUCCESS] [1/2] examples/simple
✅ [SUCCESS] [2/2] examples/python-package
======================================================================
Summary: 2 passed
----------------------------------------------------------------------
✅ [SUCCESS] examples/python-package
✅ [SUCCESS] examples/simple
======================================================================
❯ bake post-update
[34mSTART[0m Syncing managed content[33m...[0m
[1;32m✅ SUCCESS[0m bake.lock: written
[1;32m✅ SUCCESS[0m managed content up to date
exit=0
```

The run changed workflow pins, `bake.lock` and expected template files; those incidental changes were discarded.
