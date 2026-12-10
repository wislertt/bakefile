# How personal repos build, publish and compose commands

Surveyed on 2026-12-08 for the [stepped commands map](../map.md): zerv, leetcode-py, portfolio, resume-as-code, dotfiles, content-factory, agent-home, xbrain, ai-coding-crash-course and example-zerv-flow. Paths are relative to each repo.

No repo hand-writes `run_stepped`, `Steps` or `Step`. Every multi-part build, publish or deploy is plain sequential Python, or separate CI steps.

## zerv

**Bakebook** (`bakefile.py:22-43`): `WheelMixin`, `ZervTestMixin`, `CodegenMixin`, `ZervFlowMixin`, `CrateMixin`, `RootPythonLintMixin`, `RustSpace`, `PythonSpace`, `NpmMixin`, `BunSpace`, `BaseLibSpace`. The three language Spaces come from the local staging package `bakelib_next`.

**Publishers**

- `bakelib_next/spaces/python/pypi.py:13-19` and `bakelib_next/spaces/rust/crates.py:13-19` subclass bakelib's publishers only to make `_pre_publish_setup` aware of a dry run.
- `scripts/mixins/wheel.py:115-126` defines zerv's own `PyPIPublisher`, which builds with maturin, and adds `maturin sdist` only when the target is `x86_64-unknown-linux-gnu`.
- There is no npm publisher yet.

**`WheelMixin`** (`scripts/mixins/wheel.py:129-223`)

- `publish` (l.164-182) takes `--registry` (`test-pypi`, `pypi` or `crates`), `--token`, `--version` and `--target`. It sets `self._target = target` and calls `super().publish(...)`: the target reaches the build through instance state, then is copied onto the publisher in `get_publisher` (l.150-162).
- `build` (l.184-203) takes `--target` and no `--version`: remove `dist/`, build the wheel, extract the binary, return its `Path`. It shadows `BunSpace.build` through the MRO.
- `_pre_publish_setup` (l.208-223) and the publisher's `_build_for_publish` are overridden, both private.

**What `bake publish --registry pypi --target T --version V` does, in order**

1. Token: written to the keyring vault, also on a dry run.
2. `maturin develop`, then a symlink into the venv: the version bump calls zerv itself, so zerv must be built first.
3. Remove `target/package` and `dist`, whatever the registry.
4. Remove `python/src/*.data`.
5. Version bump into `Cargo.toml`, `pyproject.toml` and `package.json`.
6. `maturin build --release --strip --out ../dist/ [--target T]`.
7. Linux only: check the wheel's glibc or musl claim.
8. `maturin sdist`, one target only.
9. `uv publish`. A missing token means a dry run. "Already exists" only warns, so a re-run is safe.
10. Restore the version files.
11. Exit 1 on an auth or other error.

For `--registry crates`, 2 to 4 still run, the build is a no-op and the upload is `cargo publish --allow-dirty`, which compiles itself.

**Workflows**

- `publish-pypi.yml:28-109`: an 8-leg matrix, each leg `bake publish --registry R --version V --target T`. Each leg builds and uploads its own wheel. No artifact passes between jobs.
- `publish-crates.yml:58-66`: one job.
- `build-bin.yml:28-134`: the same 8 targets. `bake version V` (l.100-106, nothing restores it), then `bake build --target T` (l.117-122), then an upload to the GitHub release. Here the version reaches the build through the files on disk.
- `cd.yml`: `publish-test-pypi` (l.131) and `publish-pypi` (l.144) are separate jobs and each rebuilds all 8 wheels. `publish-crates` (l.157-160) needs `release-bin`.
- `ci.yml`: `publish-test-pypi` on a label (l.133-145), a crates dry run with an empty token (l.147-155).

**npm plan** (`.tracker/backlog/npm-publish.md`)

- build-bin uploads its binaries as workflow artifacts; one job collects them, makes 8 platform packages and the main package, and packs all 9.
- Upload order: the 8 platform packages first, the main package last.
- A version already on npm counts as success.
- A rehearsal against a Verdaccio container, with an install and `zerv --version`, before the real registry.
- Trusted publishing (OIDC), no stored token. `bake -n publish` should read no secret and write nothing outside the repo.

**Other multi-part commands**

- `test` (`scripts/mixins/testing.py:76-91`): rust, then python (with `maturin develop`), then js (with `cargo build`). CI runs them as separate jobs (`test.yml:106-329`).
- `smoke-js` (`scripts/mixins/npm.py:75-135`): build, platform packages with a fake version, `npm pack`, install, run.
- `codegen` (`scripts/mixins/codegen.py:10-41`): generate, write, format, and with `--check` a git diff.

## Other repos

- **leetcode-py**: `publish` not overridden; `cd.yml` has one job per registry. `check-consistency` (`bakefile.py:202-267`) generates in parallel, converts, formats, calls `self.lint(exclude=DOCS_GEN_STEPS)` in the middle, checks for drift and restores in a `finally`; `--backup` skips to the drift check. `test-reproducibility.yml:49-95` chains seven bake commands as separate CI steps.
- **portfolio**: `test` (`bakefile.py:145-190`) is three gates. `verify` (l.261-266) and `perf` (l.269-324) start with `self.build()`, then a preview server, then checks; `perf` runs Lighthouse for mobile and desktop.
- **resume-as-code**: `build` overridden as two commands (`bakefile.py:89-92`); `test` is `build()` then coverage; `serve` has `--build/--no-build` (l.214-230).
- **dotfiles**: `apply` (`src/python/commands/apply.py:30-35`) is four parts and is also added as a setup-dev step (`setup_update.py:127`). Its e2e workflow runs `setup-fnox`, `secret set`, `setup-dev`, `assert-setup-dev`, `apply` one by one. It uses `remove`, `replace(..., after=...)`, `machine_lock="brew"` and `interactive=True` on the existing hooks.
- **content-factory**: `lint` is `super().lint()` plus a check; `gc` is fetch, mirror (only with `--cloud`), then `dvc gc`, forced to run for real under `-n`.
- **agent-home, xbrain, content-factory**: still override hooks from before stepped commands (`_lint_fast`, `_setup_project`, `_update_project`), which current bakelib no longer has.
- **example-zerv-flow, ai-coding-crash-course**: nothing multi-part beyond setup.

## Who uses which command

| Repo           | publish                                               | build                                      | deploy, bd |
| -------------- | ----------------------------------------------------- | ------------------------------------------ | ---------- |
| zerv           | overridden (`--target`, maturin, sdist, 3 registries) | own command (wheel, then binary)           | no         |
| leetcode-py    | as shipped                                            | no                                         | no         |
| portfolio      | no                                                    | `BunSpace.build`, called by other commands | no         |
| resume-as-code | no                                                    | overridden                                 | no         |

## What the design must serve

- **Composition**: a command that starts with another command's work (`verify`, `perf`, `test` calling `build`), and a stepped command called from another with a filter.
- **CI runs the parts, not the whole**: test per language, `bake version` then `bake build`.
- **Fan-out** over targets (8 legs) and registries (one job each, each rebuilding today).
- **Parts that apply to one leg only**: the sdist, the Linux check.
- **Shared parameters**: `--version` to build and upload, `--target` to build, `--registry` picking the publisher.
- **Order inside an upload**: platform packages before the main one, a rehearsal before the real registry.
- **Safe re-runs**: "already exists" is success.
- **Values across parts**: the version (bumped into files, then restored), the built binary's path, binaries from 8 jobs collected into one folder.
- **A dry run differs per part**: some print, some have no dry run, one forces a real run.

## Step hooks overridden today

All on the three existing hooks, none for build, publish or deploy:

- `_get_lint_steps`: zerv (`scripts/mixins/root_lint.py:12`, `crate.py:36`, both `bakelib_next` Spaces), leetcode-py (`bakefile.py:67`), portfolio (`bakefile.py:95`), resume-as-code (`bakefile.py:83`), dotfiles (`commands/lint.py:12`, `global_skills.py:172`).
- `_get_update_steps`: zerv's three `bakelib_next` Spaces, dotfiles (`setup_update.py:134`).
- `_get_setup_dev_steps`: dotfiles (`setup_update.py:109`).
