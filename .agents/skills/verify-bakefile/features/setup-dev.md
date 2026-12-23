# Set up a repo

`bake setup-dev` makes a fresh clone ready to work in: it applies pending migrations, writes managed files, installs the mise tools and uv Python, installs dependencies and the pre-commit hooks. Plain `setup-dev` runs the tools and project tiers and needs only mise, `-s` adds the platform tier (brew, macOS only for now), and `-f` runs the project tier alone, once the tools are installed.

## Sub-features

- `setup-example` sets up bakefile's own `examples/python-package` from a copy.
- `setup-clean` sets up the same example in a container that holds only git and mise, with plain `setup-dev` and `-f`.
- `setup-downstream` sets up a fresh clone of a real downstream (leetcode-py).
- `setup-rust` sets up a fresh clone of a Rust downstream (zerv), as a contributor with only mise does.
- `setup-release-age` shows the lines `release_age_days` adds to each tool's config file, and when mise asks for trust.

## How to get to it (user POV)

- `bake setup-dev` in a freshly cloned repo, `-f` to run it again quickly. `--plan` lists the steps by tier.

## Driving it with the sandbox shell

Preconditions:

- The Doctor passes in `$RUN/leetcode-py`, and nothing else ran there yet (the Doctor's `bake --version` builds `.venv`; that is expected).

- **Plan.** Run `bake setup-dev --plan`. The platform tier holds the brew steps; the tools tier holds `mise-tools` and `uv-python-upgrade`.
- **Set up.** Run `bake setup-dev -v > "$RUN/evidence/setup-dev.log" 2>&1; echo "exit=$?" >> "$RUN/evidence/setup-dev.log"`. Exit code `0`, the summary reads `✓ setup-dev  7 passed, 4 not run` (counts may move with leetcode-py, and a `✓` line with no `failed` passes); `.venv/`, `mise.lock` and `.git/hooks/pre-commit` exist; mise tools sit under `$RUN/home`.
- **Baseline.** Then `git add -A`, so the next step's `git diff --stat` shows only what it changed.
- **Set the release age.** leetcode-py leaves it unset, so `bake setup-dev --plan` lists no `release-age` step. Add `release_age_days = 1` to the class in the clone's `bakefile.py`; the plan now lists the step after `clean`.
- **Preview the lines.** Run `bake --dry-run setup-dev --no-tiers --include release-age`. Exit code `0`, with `Would add [settings] minimum_release_age = '1d' to .mise.toml`, then `mise lock` and `mise lock --check`, and `Would add [tool.uv] exclude-newer = '1 day' to pyproject.toml`, then `uv lock`. `git diff --stat` lists `bakefile.py` only. Renovate's line is not here: `managed-content-sync` writes it.
- **Keep an existing value.** Add `minimum_release_age = "3d"` under `[settings]` in `.mise.toml` and run the preview again. It prints `Kept [settings] minimum_release_age = '3d' in .mise.toml: release_age_days = 1 needs '1d'`, and no `mise lock`.
- **mise trust.** Run `unset MISE_TRUSTED_CONFIG_PATHS` in this shell, then `bake lint --no-tiers --include pending-migrations`, which makes bake run `mise list`. It fails with `are not trusted` and names `mise trust`, since `.mise.toml` holds other settings. Replace `.mise.toml` with a `[settings]` of only `minimum_release_age = "1d"` and a `[tools]` of only `uv = "latest"`: the same command passes, while `mise ls --local` by hand is still refused. No `trusted-configs` folder appears in `$RUN/home/.local/state/mise` that was not there before.
- **Undo.** Run `git restore bakefile.py .mise.toml`, and start the next drive in a fresh shell, which sets the trust again.
- **Rust clone.** In a fresh shell run `. "$RUN/env.sh" && git clone https://github.com/wislertt/zerv "$RUN/zerv" && cd "$RUN/zerv"`, then `uv add --dev --no-sync "bakefile @ $(cat "$RUN/wheel.txt")"` (no `[lib]`: it pulls in the published `zerv-version`, a circular dependency). `mise ls --local` is refused, since `env.sh` trusts leetcode-py alone, so run `mise trust` as a contributor does. Then `bake setup-dev -v > "$RUN/evidence/setup-rust.log" 2>&1; echo "exit=$?" >> "$RUN/evidence/setup-rust.log"`. Exit code `0`, with a `✓` row for `rustup`; `rustup show home` prints `$RUN/home/.rustup`.

## Gotchas

- Plain `setup-dev` leaves out the platform tier; report `-s` as not driven.
- A migration that needs a person's decision stops with the step reporting `exit 2` (`bake` itself exits `1`) and says what to do (on 2026-12-20, `move-to-arbitre`: rename `.github/jactionlint.yaml` to `.github/arbitre.yaml`). Doing what it says (`git mv`) and rerunning is the user's path, and the stop is the expected behaviour, not a failure. Record it in the evidence.
- `env.sh` trusts the whole clone through `MISE_TRUSTED_CONFIG_PATHS`, which hides mise's refusal, and mise trusts every config when `CI` is set. The trust check needs both unset.
- `-n` before the command is a dry run (`bake -n setup-dev`); after it, it is `--no-tiers` and the steps run for real. Write `--dry-run` and `--no-tiers` in full.
- The dry run cannot show a failed re-lock putting the config file back: `tests/unit/bakelib/spaces/base/test_release_age.py` covers it.
- A step that fails with `update add_contributing_intro in bakefile.py` met leetcode-py's own override of a managed template that changed: record it as drift in leetcode-py. To drive release age past it, make `_get_managed_files` in the clone return `managed_files`.
- Do not `git commit` in the clone: its pre-commit hook runs `bake lint`, which rewrites files and fails the commit. Stage with `git add -A` instead.
