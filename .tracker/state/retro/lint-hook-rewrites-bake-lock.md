# The lint hook rewrites `bake.lock` when a commit splits synced files

Label: Automated checks
Seen: 2026-12-21
Seen: 2026-12-22

The pre-commit `lint` hook rewrites `bake.lock` when a staged managed file's hash differs from the staged lock, so a commit that splits `.github/settings.yml` from the workflow changes fails with "files were modified by this hook". Committing every file `bake update-expected` synced together avoids it.

An edit inside an Editable block of `AGENTS.md` does the same, since the lock keeps the block's text.
