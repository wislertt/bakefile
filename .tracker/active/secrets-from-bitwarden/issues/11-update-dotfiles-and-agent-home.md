# 11: Update dotfiles and agent-home to the seed-secret release

Status: resolved

**What to build:** Work in the dotfiles and agent-home repos, tracked here. Both bump bakefile to the release with 06 and 08 and use `fnox_seed_secrets`. dotfiles' new-Mac steps run `bake setup-fnox` after setup-dev.

**Blocked by:** 06, 08, and a bakefile release containing them

- [x] dotfiles' secrets and apply commands and their tests use the new name and pass
- [x] agent-home's `bakefile.py` uses the new name and `bake setup-dev` runs without prompting
- [x] dotfiles' new-Mac steps name `bake setup-fnox` after setup-dev

## Comments

- 2026-12-12: Done in the working trees of dotfiles and agent-home, not yet committed. dotfiles: `bake lint` and `bake test` (368) pass, and `bake -n apply` passes its Assert. bakelib has no `_assert_bootstrap_secrets` replacement, so dotfiles' Apply checks each seed secret itself. agent-home: `bake lint` passes and `bake setup-dev` passes 13 steps with no prompt.
- 2026-12-12: The new-Mac steps run `bake setup-fnox` before setup-dev, not after: setup-dev ends with `bake apply`, whose Assert fails while the seed secret is missing. dotfiles' fresh-machine CI already runs them in that order.
- 2026-12-12: Left for the owner: review and commit both repos.
- 2026-12-12: Both repos are committed and landed: dotfiles on bakefile 0.0.108 (0.0.107 failed setup-dev's `clean`, which deleted the running venv; 0.0.108 fixes it), dotfiles-private on 0.0.108, and agent-home on the renamed seed secrets and then 0.0.108 by `bake update`. dotfiles' CI passed, fresh-machine e2e on macOS and Ubuntu included. Resolved.
