# Managed content

`bake managed-content` (`bake mc`) owns files a Space writes into a repo, apart from their editable blocks, and records them in `bake.lock`. `setup-dev` writes them, `update` refreshes them and `lint` fails on drift.

## Sub-features

- `mc-check` lists the managed files and their editable blocks and reports drift.
- `mc-refresh` rewrites managed files from the Bakebook, keeping editable blocks.
- `mc-dropped-block` keeps an edit of a block, and stops instead of guessing when the template dropped another block before the edit was locked.

## How to get to it (user POV)

- `bake mc view`, `bake mc view <path>`, `bake mc sync`, `bake mc lock`.

## Driving it with the sandbox shell

Preconditions:

- `setup-dev` passed in `$RUN/leetcode-py`.

- **View.** Run `bake mc view`. Exit code `0`; it lists every managed file with its editable block count, the `.github/workflows/*.yml`, `.gitignore`, `.worktreeinclude`, `AGENTS.md` and `CONTRIBUTING.md` among them, then the files with none.
- **Write.** `setup-dev` runs `managed-content-sync` and prints `written` per file; `update` runs `managed-content-refresh`; `lint` runs `managed-content-drift`. Read those lines in their logs.

The next four bullets share one state. The clone's `bakefile.py` lists `DeployJob("cd", "test-pypi")`, the Registry they remove (if it is gone, add that line to `_get_deploy_jobs()` and run `bake mc sync` first). Run them in one shell, after a `bake mc sync` that says `managed content up to date`:

```sh
CD=.github/workflows/cd.yml
mkdir -p "$RUN/mc" && cp bakefile.py "$CD" bake.lock "$RUN/mc/"
restore() { cp "$RUN/mc/bakefile.py" "$RUN/mc/bake.lock" . && cp "$RUN/mc/cd.yml" "$CD"; }
edit_pin() { perl -0pi -e 's/(download-artifact)@.*/$1\@0123456789abcdef0123456789abcdef01234567 # v9.9.9/' "$CD"; }
drop_registry() { perl -ni -e 'print unless /DeployJob\("cd", "test-pypi"\)/' bakefile.py; }
look() { grep -c '^    .*deploy-test-pypi:' "$CD"; grep -c v9.9.9 "$CD"; cat "$CD" bake.lock | shasum; }
```

`look` prints the count of test-pypi jobs, the count of edited pins and a checksum of both files. A `!` note about `pin_check_deploy_test_pypi_jdx_mise_action` is expected when the jobs go: the clone's `bake.lock` holds that pin.

- **Edit kept.** Run `edit_pin; bake mc sync; look`. Exit code `0` and `bake.lock  written`; `look` shows `2` jobs and `1` pin, and `bake.lock` has the pin under `editable.pin_deploy_pypi_actions_download_artifact`.
- **Edit not locked, Registry removed.** Run `restore; edit_pin; drop_registry; look; bake mc sync; look`. Exit code `2`, `the template no longer has the editable blocks` with the test-pypi blocks, then the ways out and `nothing written`. Both `look` outputs are the same: `2`, `1` and one checksum.
- **Way out.** Run `cp "$RUN/mc/bakefile.py" .; bake mc lock; drop_registry; bake mc sync; look; bake mc sync`. Every exit code is `0`: `lock` prints `bake.lock  written`, the first `sync` prints `cd.yml  written`, `look` shows `0` jobs and `1` pin, and the last `sync` says `managed content up to date`.
- **Force.** Run `restore; edit_pin; drop_registry; bake mc sync --force; look; bake mc sync`. Exit code `0` and `cd.yml  written`; `look` shows `0` jobs and `0` pins: `--force` lost the edit and printed no note about it. The last `sync` says `managed content up to date`. Then run `restore; bake mc sync`, which says `managed content up to date`, so the clone is as it was.

## Gotchas

- On an older downstream, `setup-dev` warns that a bakefile value in the fixed text differs from the Bakebook and rewrites it: expected after a Space default changed, and listed per file with `!`.
- The first `bake mc sync` after an older bakefile adds `follows.` lines to `bake.lock`. A note that starts with `bake.lock does not say whether you changed` names blocks it kept as the repo's: expected only for a file edited since that older lock, or one with no entry in `bake.lock`.
- Removing the first Registry with an edit not locked leaves a file that cannot be read, so `sync` exits `2` with `expected '...'` instead of the message above. The same way out works.
- A second edit of a pin already in `bake.lock` is not stopped when the Registry goes: the lock proves which block it belongs to. So the stop case starts from `restore`.
