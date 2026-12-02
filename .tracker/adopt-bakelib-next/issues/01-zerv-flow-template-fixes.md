# 01: Zerv flow template fixes

**What to build:** A project on the zerv flow gets correct release tags and readable CD job names, and can change `concurrency` in ci and cd without copying the templates. This is everything zerv's staging package copies templates for (spec: Zerv flow job fixes, user stories 32, 55 to 57).

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] `create-version-prefix-tags` needs `semantic-release` and `zerv-versioning`, and runs only when semantic-release published a new release
- [x] Only the guard is ported from zerv's copy; bakelib's newer zerv pins stay
- [x] Every CD versioning job has a `name:`
- [x] ci and cd have an editable block named exactly `concurrency` around the whole `concurrency:` mapping, with today's text as the default and a `# (editable)` marker
- [x] A repo's stored `concurrency` value (as in zerv's `bake.lock`) carries over through sync
- [x] Expected template outputs and block snapshots updated; `jactionlint` passes on the rendered workflows

## Comments

- Job names follow the job key (`name: zerv-versioning`, `name: create-version-prefix-tags`), as `semantic-release` already did.
- Only ci and cd got the `concurrency` block here; security and semantic-pull-request are left to ticket 12.
- The repo's own `.github/workflows/ci.yml`, `cd.yml` and `bake.lock` were re-synced so `bake lint` has no drift.
