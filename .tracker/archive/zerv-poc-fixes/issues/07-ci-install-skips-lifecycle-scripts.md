# CI installs skip lifecycle scripts whatever the install command

Type: task
Status: resolved

## What to build

`_skipping_lifecycle_scripts` in `src/bakelib/spaces/node/space.py` adds `--ignore-scripts` only to the command string equal to `BUN_INSTALL` (and `NPM_INSTALL` for NpmSpace). Add it to every install segment (`bun install`, `bun i`, `bun add`; `npm ci`, `npm install`, `npm i`) of the CI install commands by matching words, so a subclass that changes the command keeps the flag. Do not add it twice. Staged for bun in zerv `bakelib_next/spaces/node/space.py`.

## Acceptance criteria

- [ ] A BunSpace subclass returning `bun install --frozen-lockfile --cwd nodejs` gets `--ignore-scripts` in CI; same for NpmSpace with a changed command
- [ ] A command already carrying the flag is unchanged; tests cover both Spaces
