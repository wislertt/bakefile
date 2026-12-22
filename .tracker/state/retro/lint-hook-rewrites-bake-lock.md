# The lint hook rewrites `bake.lock` when a commit splits synced files

Label: Automated checks
Seen: 2026-12-21 (`dora/debriefs/2026-12-21-16-implement.md`)

The pre-commit `lint` hook rewrites `bake.lock` when a staged managed file's hash differs from the staged lock, so a commit that splits `.github/settings.yml` from the workflow changes fails with "files were modified by this hook". Committing every file `bake update-expected` synced together avoids it.
