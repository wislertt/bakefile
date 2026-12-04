# 07: setup-dev and update as stepped commands

Type: grilling

Status: resolved

## Question

How do setup-dev and update become priority-ordered step dicts, given three things a flat list of zero-argument steps does not cover (found in ticket 02's survey)?

- **The process boundary in update:** after the upgrades, `update` re-runs bake as `post-update` so the new code is imported, and the "after upgrade" steps run there. One dict or two stepped commands?
- **The platform context:** platform steps run inside `_platform_tools_context()` and take `platform` as an argument. Is the platform tier one step, or does each platform step enter the context itself?
- **Step size:** some steps pass a value to the next (dotfiles computes the machine name, then syncs the signing key with it). What is the rule for when several commands are one step?

Also name the priority ladders for setup-dev and update, and say how a step that depends on a child's own CLI flag (leetcode-py's `lint --skip-docs`) is written.

## Answer

Settled with the user on 2026-12-02 in one grilling session, after reading `src/bakelib/spaces/base/_tools.py`, `managed_content.py`, the stack Spaces and leetcode-py's `lint --skip-docs`.

### The process boundary in update

One dict, `_get_update_steps()`. The boundary is a stage, `UpdateStage.POST`:

- `bake update` runs every selected step below `POST`, then starts the hidden `bake post-update`.
- `post-update` builds the same dict from the newly installed code and runs the steps at or above `POST`. Applying migrations is a named step there (`apply-migrations`), beside `managed-content-refresh`.
- The tier, `--fail-fast`, `--include` and `--exclude` flags are passed on to `post-update`.
- No second process starts when no selected step sits at or above `POST`.

A child edits one dict and does not deal with the two processes.

### The platform context

It belongs to the tier, not to a step.

- Every step takes no arguments. `_platform_tools_context()` and the `platform` parameter go away (today's code passes `platform` and never uses it).
- The runner applies the dry-run override to every step whose tier is `platform`, and prints the "Detected platform" line and the unsupported-platform warning once per run, before the first platform step.
- A step that needs the platform reads `self.ctx.platform`, a new property on the context. Passing `platform` into platform-tier steps was rejected: two step signatures, and a step moved between tiers would break.

```python
def _apt_install(self) -> None:
    if self.ctx.platform == "linux":
        self.ctx.run("sudo apt-get install -y graphviz")
```

### Step size

A guideline for the docs, not enforced; a child repo sizes its own steps as it likes, and the built-in Spaces follow it:

- A step is the smallest unit a project would want to replace, drop, or see pass or fail on its own line.
- Steps do not pass values to each other. Commands that share a computed value, or make no sense apart, are one step whose `run` is a method (dotfiles: machine name plus signing key sync). A value several steps need comes from a method on the Space.
- Example: `uv lock --upgrade` and `uv sync` are one step; `mise upgrade`, `uv python upgrade` and `uv tool upgrade` are three.

### Stages

The same five names in both commands, as two enums (`SetupDevStage`, `UpdateStage`), because `POST` means "new process" only in update: `PRE = 10`, `PLATFORM = 20`, `TOOLS = 30`, `PROJECT = 40`, `POST = 50`.

| Stage      | setup-dev                                                                                                          | update                                                                    |
| ---------- | ------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------- |
| `PRE`      | `apply-migrations`, `managed-content-sync`                                                                         | `managed-content-lock`                                                    |
| `PLATFORM` | `brew`, `mise`                                                                                                     | `brew`                                                                    |
| `TOOLS`    | mise tools, the Python, Rust and submodule tool steps                                                              | the mise, uv python and uv tool upgrades                                  |
| `PROJECT`  | `clean`, `pre-commit-install`, `bakefile-sync`, `install-dependencies`, then child steps (fnox, DVC) in dict order | pre-commit autoupdate, the bakefile, uv, cargo and other project upgrades |
| `POST`     | empty in bakelib, free for a child                                                                                 | the process boundary: `apply-migrations`, `managed-content-refresh`       |

- `PRE` means: with the code and files as they are, before anything changes.
- **Behaviour change:** in setup-dev `managed-content-sync` moves from just before the clean to `PRE`, before the platform and tools steps. It is pure Python and needs no installed tool.
- Step names in the table are indicative; the exact names and each step's `parallel`, `machine_lock` and `interactive` are for Built-in step audit.

### Step types and default priority

- One frozen `Step` base (`run`, `priority`, `parallel`, `machine_lock`, `interactive`) with a thin subclass per command (`LintStep`, `SetupDevStep`, `UpdateStep`) that fixes the tier type and defaults.
- **Default priority, one rule for every stepped command:** each step type declares a default stage for each of its tiers, and a step without a `priority` gets the default of its tier. `SetupDevStep` and `UpdateStep`: platform to `PLATFORM`, tools to `TOOLS`, project to `PROJECT`. `LintStep`: fast and slow both to `CHECK`. A step always exposes a resolved number, never `None`.
- Tier and priority stay separate fields; a step sets `priority` only when it differs from its tier's default (`managed-content-lock` is tier project at `PRE`).
- Known surprise, accepted: changing a replaced step's tier also moves it in time unless it sets `priority`. `--plan` prints each step's tier and stage so this is visible. Without the default, a platform step that forgot its priority would run at `PROJECT`, after the project install.
- The three group headers ("Setting up platform tools", "Setting up tools", "Setting up project", and update's three) go away: output is one flat list of rows, one per step.

```python
"brew": SetupDevStep(
    lambda: setup_brew(self.ctx), tier="platform", machine_lock="brew", interactive=True
),
"mise-tools": SetupDevStep(self._install_mise_tools, tier="tools"),
"clean": SetupDevStep(self._clean_for_setup_dev),
```

### A step that depends on a child's own CLI flag

No kwargs on `Step` and no extra tier (tiers are ordered, and "without docs generation" is a subset by topic, not a point on that line). Two cases:

- **A flag that turns steps on or off** is `--include` / `--exclude` by name, which every stepped command takes on the CLI and as Python arguments. leetcode-py drops its `lint` override and `--skip-docs`: its four scripts become lint steps at `LintStage.PRE_FORMAT`, and the consistency check calls `self.lint(exclude=["gen-*"])`.
- **A flag whose value changes what a step does** is a field on the child's extended `<Command>Options` model, and the step reads it from there. The mechanics belong to Command options models, where the case is noted.

### The old override points

Removed with no compatibility layer: `_setup_platform_tools`, `_setup_tools`, `_setup_project`, `_update_platform_tools`, `_update_tools`, `_update_project` and the three fixed-spot hooks (`_get_setup_dev_steps_before_clean`, `_get_update_steps_before_upgrade`, `_get_update_steps_after_upgrade`). `_get_setup_dev_steps()` and `_get_update_steps()` are the only extension points, and every built-in Space is rewritten onto them. `_get_install_commands()` stays, because CI install reads it too; the `install-dependencies` step runs it. Breaking for the company Space layer and the work repos: release notes carry a before and after example.

## Comments

- 2026-12-02: Steps collection type amends "A step always exposes a resolved number, never `None`": a step's priority is `None` unless set and is resolved from its tier when the command runs, so a replaced step whose tier changes moves to that tier's stage. It also makes the hooks return `Steps` instead of a dict. Command options models supersedes the "flag whose value changes what a step does" bullet: there are no options models.
