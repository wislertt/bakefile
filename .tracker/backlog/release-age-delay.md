# One release-age delay for every updater

Status: needs-triage

Raised on 2026-12-06 after zerv 0.8.48 went out as a partial release (see "Adoption" in [the stepped commands notes](../active/stepped-commands/notes.md)). A delay before taking a new release guards against supply-chain attacks (a malicious version is often yanked within days) and against partial releases.

## Problem

- bakelib already delays one updater: `GitHubActionsSpace` runs `actions-up --min-age 3` (the constant `ACTIONS_UP_MIN_AGE_DAYS`) in `bake update` and when bumping action pins.
- Every other updater takes a release the moment it is published: `uv lock --upgrade` (`PythonSpace`), `bakefile lock --upgrade` (an inline `bakefile.py`), `pre-commit autoupdate`, `cargo update`, `bun update`, `npm update`, `mise upgrade`, and Renovate (the managed `renovate.json5` sets no `minimumReleaseAge`).
- The idea is the same everywhere, so it should be one number, set once.

## Proposal

- One setting on the Space, in the style of `dvc_keep_days`: for example `release_age_days: ClassVar[int] = 3`, starting from today's actions-up value. Every updater reads it, and a repo overrides it in one place.
- **uv, in the project:** write `[tool.uv] exclude-newer = "<n> days"` into `pyproject.toml`, not a flag on `bake update`. Checked with uv 0.13.13:
    - uv records it in `uv.lock` (`exclude-newer-span = "P7D"` for "7 days"), so `uv lock`, `uv add`, `uv sync` and Renovate's lock updates all respect it.
    - With only `--exclude-newer` or `UV_EXCLUDE_NEWER`, a later command without it fails `uv lock --check` (so `uv sync --locked` fails in CI), and a plain `uv lock` prints "Global exclude-newer cutoff removed" and drops it from the lock.
- **uv, inline `bakefile.py` (PEP 723):** the same `[tool.uv]` table inside the `# /// script` block. Checked: `uv lock --script`, `uv add --script` and an unlocked `uv run` all respect it.
- **Exemptions:** `exclude-newer-package = { zerv-version = false }`.
    - Permanent for your own packages, which should flow at once.
    - Temporary for an urgent CVE fix: add the entry, `uv lock --upgrade-package <pkg>`, and remove it after the window. Adding an entry moves nothing by itself; the upgrade is needed (checked).
- **Renovate:** set `minimumReleaseAge` to the same number, or Renovate opens PRs for versions uv refuses to lock.
- **Writing it:** no uv command writes `[tool.uv]` (checked: `uv add --exclude-newer` applies to that resolution only and writes nothing). A `setup-dev` step would edit with tomlkit (already a dependency), for `pyproject.toml` and the PEP 723 block:
    - adds the key only when missing, never overwriting a user's window or exemptions;
    - re-locks right after, so the lock matches;
    - stays idempotent when `toml-sort-pyproject` moves the table.

## Open questions

1. Which other updaters support a release-age option, and how each spells it. Not yet checked: pre-commit, cargo, bun (`bunfig.toml`), npm, mise. An updater with none is either documented as not covered or left alone.
2. The number: 3 days (today's actions-up value) or longer. A longer window is safer, but security fixes wait longer.
3. Default on for every repo, or opt-in? It changes how users' projects resolve, so it needs a changelog note, and likely an ADR if it is on by default.
4. Whether `bake update` should report what the delay held back (a newer version exists but is too young), so a pending fix is visible.
5. Where the setting lives when several Spaces combine (Python, Node, Rust, GitHub Actions): the base Space, so it is one attribute.

## Related

bakefile's own tests set `UV_EXCLUDE_NEWER="1 hour"` (in `pytest_configure`). That is right for throwaway test environments, where nothing persists for a lock to disagree with, and it is separate from this project-wide policy.

## Comments

- 2026-12-15 retro: in agent-home, `bake update` locked bakefile 0.0.114 in `bakefile.py.lock` while mise skipped 0.0.114 under its 24h `minimum_release_age` and installed 0.0.112, so the lock and the CLI disagree on the release-age rule. One shared delay would cover the lock as well as mise.
