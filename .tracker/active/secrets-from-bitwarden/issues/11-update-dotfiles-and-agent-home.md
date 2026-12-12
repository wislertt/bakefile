# 11: Update dotfiles and agent-home to the seed-secret release

Status: ready-for-agent

**What to build:** Work in the dotfiles and agent-home repos, tracked here. Both bump bakefile to the release with 06 and 08 and use `fnox_seed_secrets`. dotfiles' new-Mac steps run `bake setup-fnox` after setup-dev.

**Blocked by:** 06, 08, and a bakefile release containing them

- [ ] dotfiles' secrets and apply commands and their tests use the new name and pass
- [ ] agent-home's `bakefile.py` uses the new name and `bake setup-dev` runs without prompting
- [ ] dotfiles' new-Mac steps name `bake setup-fnox` after setup-dev
