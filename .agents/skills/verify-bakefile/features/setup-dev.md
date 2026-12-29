# Set up a repo

`bake setup-dev` makes a fresh clone ready to work in: it applies pending migrations, writes managed files, installs the mise tools and uv Python, installs dependencies and the pre-commit hooks. Plain `setup-dev` runs the tools and project tiers and needs only mise, `-s` adds the platform tier (brew, macOS only for now), and `-f` runs the project tier alone, once the tools are installed.

## Sub-features

- `setup-example` sets up bakefile's own `examples/python-package` from a copy.
- `setup-clean` sets up the same example in a container that holds only git and mise, with plain `setup-dev` and `-f`.
- `setup-downstream` sets up a fresh clone of a real downstream (leetcode-py).
- `setup-rust` sets up a fresh clone of a Rust downstream (zerv), as a contributor with only mise and a C compiler does.
- `setup-release-age` shows the lines `release_age_days` adds to each tool's config file, and when mise asks for trust.

## How to get to it (user POV)

- `bake setup-dev` in a freshly cloned repo, `-f` to run it again quickly. `--plan` lists the steps by tier.

## Driving it with the sandbox shell

Preconditions:

- The Doctor passes in `$RUN/leetcode-py`, and nothing else ran there yet (the Doctor's `bake --version` builds `.venv`; that is expected).
- For the Rust clone, a C compiler (`cc`; on Debian, `gcc` and `libc6-dev`) is on the machine before the first `bake` command there. zerv's dev group builds zerv's own Rust package, so without one the environment bake needs fails to build with ``linker `cc` not found``.

- **Plan.** Run `bake setup-dev --plan`. The platform tier holds the brew steps; the tools tier holds `mise-tools` and `uv-python-install`.
- **Set up.** Run `bake setup-dev -v > "$RUN/evidence/setup-dev.log" 2>&1; echo "exit=$?" >> "$RUN/evidence/setup-dev.log"`. Exit code `0`, the summary reads `✓ setup-dev  8 passed, 1 skipped, 4 not run` where `gh` is not installed, the skipped step being `github-settings` (counts may move with leetcode-py, and a `✓` line with no `failed` passes); `.venv/`, `mise.lock` and `.git/hooks/pre-commit` exist; mise tools sit under `$RUN/home`. If it stops at `apply-migrations` with `update CONTRIBUTING_SETUP in bakefile.py`, follow the gotcha on leetcode-py's `CONTRIBUTING.md` override below, then run it again.
- **Run it again, project tier only.** Run `bake setup-dev -f`. Exit code `0`, and the summary reads `✓ setup-dev  6 passed, 1 skipped, 6 not run` without `gh`.
- **Baseline.** Then `git add -A`, so the next step's `git diff --stat` shows only what it changed.
- **Turn the release age off and on.** leetcode-py leaves `release_age_days` at its default, 1, so the runs above added the lines and `bake setup-dev --plan` lists the `release-age` step after `clean`. Add `release_age_days = None` to the class in the clone's `bakefile.py`: the plan lists no such step. Then set it to `1`, and delete the `minimum_release_age` line from `.mise.toml` and the `exclude-newer` line from `pyproject.toml`.
- **Preview the lines.** Run `bake --dry-run setup-dev --no-tiers --include release-age`. Exit code `0`, with `● Would add [tool.uv] exclude-newer = '1 day' to pyproject.toml`, then `uv lock`, and `● Would add [settings] minimum_release_age = '1d' to .mise.toml`, then `mise lock` and `mise lock --check`. `git diff --stat` is the same before and after. Renovate's line is not here: `managed-content-sync` writes it.
- **Keep an existing value.** Add `minimum_release_age = "3d"` under `[settings]` in `.mise.toml` and run the preview again. It prints `Kept [settings] minimum_release_age = '3d' in .mise.toml: release_age_days = 1 needs '1d'`, and no `mise lock`.
- **mise trust.** Run `unset MISE_TRUSTED_CONFIG_PATHS; export MISE_STATE_DIR="$RUN/mise-state"` in this shell, since `setup-dev` left the clone trusted in the run's own state folder, then `bake lint --no-tiers --include pending-migrations`, which makes bake run `mise list`. It fails with `are not trusted` and names `mise trust`, since `.mise.toml` holds other settings. Replace `.mise.toml` with a `[settings]` of only `minimum_release_age = "1d"` and a `[tools]` of only `uv = "latest"`: the same command passes, while `mise ls --local` by hand is still refused. No `trusted-configs` folder appears in `$RUN/mise-state`.
- **Undo.** Run `git restore bakefile.py .mise.toml pyproject.toml`, and start the next drive in a fresh shell, which sets the trust again.
- **Rust clone.** In a fresh shell run `. "$RUN/env.sh" && git clone https://github.com/wislertt/zerv "$RUN/zerv" && cd "$RUN/zerv"`. `mise ls --local` is refused, since `env.sh` trusts leetcode-py alone, and so is `uv` when it is a mise shim, so run `mise trust` first, as a contributor does. Then `uv add --dev --no-sync "bakefile @ $(cat "$RUN/wheel.txt")"` (no `[lib]`: it pulls in the published `zerv-version`, a circular dependency), and check that `bake --version` prints `0.0.0+checkout`. Then `bake setup-dev -v > "$RUN/evidence/setup-rust.log" 2>&1; echo "exit=$?" >> "$RUN/evidence/setup-rust.log"`. Exit code `0`, with no `rustup` row: `mise-tools` installs Rust. `.mise.toml` no longer lists `aqua:rust-lang/rustup`, `mise ls --local rust` names `rust-toolchain.toml` as the source, `cargo --version` prints the version pinned there, and `rustup show home` prints `$RUN/home/.rustup`.

## Gotchas

- Plain `setup-dev` leaves out the platform tier; report `-s` as not driven.
- A migration that needs a person's decision stops with the step reporting `exit 2` (`bake` itself exits `1`) and says what to do (on 2026-12-20, `move-to-arbitre`: rename `.github/jactionlint.yaml` to `.github/arbitre.yaml`). Doing what it says (`git mv`) and rerunning is the user's path, and the stop is the expected behaviour, not a failure. Record it in the evidence.
- `env.sh` trusts the whole clone through `MISE_TRUSTED_CONFIG_PATHS`, which hides mise's refusal, and mise trusts every config when `CI` is set. The trust check needs both unset.
- `-n` before the command is a dry run (`bake -n setup-dev`); after it, it is `--no-tiers` and the steps run for real. Write `--dry-run` and `--no-tiers` in full.
- The dry run cannot show a failed re-lock putting the config file back: `tests/unit/bakelib/spaces/base/test_release_age.py` covers it.
- A step that fails with `update CONTRIBUTING_SETUP in bakefile.py` met leetcode-py's own override of `CONTRIBUTING.md`, a managed template that changed: record it as drift in leetcode-py. The first `bake setup-dev` meets it at `apply-migrations`, before any other step. To drive past it, delete the `drop_contributing_setup` line from `_get_managed_files` in the clone, and return `managed_files`.
- Until `bake lint` has passed in the clone, stage with `git add -A` rather than commit: the pre-commit hook runs `bake lint`, which fails the commit when it rewrites a file. `deploy-events.md` commits after that.
- `bake check-setup-dev` in a checkout of bakefile itself fails 8 unit tests (help text, `FORCE_COLOR` and line wrapping) in a container that sets `NO_COLOR` and `COLUMNS`. Run `env -u NO_COLOR -u COLUMNS bake check-setup-dev`, which passes. `env.sh` sets `NO_COLOR` too.
