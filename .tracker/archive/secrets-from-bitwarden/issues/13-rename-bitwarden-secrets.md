# 13: Rename Bitwarden secrets to the naming pattern

Status: resolved

**What to build:** Every Bitwarden secret follows the spec's naming pattern, `sc-{env}-{issuer}-{scope}-{kind}`, and every `fnox.toml` that references one (bakefile, dotfiles, agent-home) uses the new name, with no read broken in between. First check the spec's "To verify before renaming secrets" facts. Then, per secret: create it under the new name with the same value and a note (purpose, users), switch the `fnox.toml` entries, check the read, and delete the old name. No value is ever printed. Writing to Bitwarden and to other repos needs the owner's go-ahead.

**Blocked by:** 02

- [x] An hour or more after ticket 02's revokes, fetches in bakefile, dotfiles (both profiles) and agent-home still pass, and so does a dotfiles CI re-run
- [x] The two secrets that held copies of the revoked tokens are deleted (`BWS_ACCESS_TOKEN_WISL` in `ci`, and the old Mac token's copy in `personal`)
- [x] The three facts in the spec's "To verify" list are checked, and the spec records the results
- [x] dotfiles' real values are `sc-p-…` in `personal`, its dummies are `sc-d-…` in `ci`, and its `ci` fnox profile overrides each secret's name
- [x] agent-home's storage keys follow the pattern; bakefile's `REMOTE_TOKEN` entry is removed (its secret `PLAY_TOKEN` does not exist and nothing reads it)
- [ ] Every renamed secret has a note with its purpose and users (deferred by the owner to the rotation work, tracked in dotfiles-private's `.tracker/backlog/secret-rotation.md`, item 7)
- [x] `bake apply` in dotfiles, a DVC pull in agent-home, a fetch in bakefile, and dotfiles CI all pass after the rename
- [x] No old name is left in Bitwarden or in any `fnox.toml`

## Comments

### 2026-12-12: scope changes approved by the owner, and progress

Scope changes:

- The AIClient2API key leaves Bitwarden. Each Mac generates its own: `aiclient2api-up` creates `~/aiclient2api/api-key` (`umask 077`, `openssl rand -hex 32`) when missing, and `claude-kiro` reads that file. `AICLIENT2API_API_KEY` is gone from dotfiles' `fnox.toml` and `SECRET_KEYS`.
- The R2 endpoint stays in Bitwarden, as `sc-p-r2-agent-home-endpoint-url`. Moving it to `.dvc/config` broke `bake dvc ping` (403), since `DvcSpace` probes with `dvc ls-url`, which ignores `.dvc/config`. The endpoint never rotates, so keeping it costs nothing.
- bakefile drops fnox entirely: `fnox.toml` is deleted and `FnoxSpace` and `fnox_seed_secrets` are gone from `bakefile.py`. This replaces removing only the `REMOTE_TOKEN` entry.
- Notes on the secrets are deferred to the rotation work.

Done:

- Deleted `BWS_ACCESS_TOKEN_WISL` (`ci`) and `BWS_ACCESS_TOKEN_WISL_MACBOOK_ABACUS` (`personal`).
- Created `sc-p-zai-glm-api-key` (`personal`), `sc-d-zai-glm-api-key` (`ci`), `sc-p-r2-agent-home-access-key-id`, `sc-p-r2-agent-home-secret-access-key` and `sc-p-r2-agent-home-endpoint-url` (`personal`), each matching its old value by hash.
- dotfiles' `fnox.toml` reads `sc-p-zai-glm-api-key`, and its `ci` profile overrides the entry with `sc-d-zai-glm-api-key` (CI still selects the profile with `FNOX_PROFILE: ci`). agent-home's `fnox.toml` reads the three `sc-p-r2-…` names.
- Checks passed: fnox fetches in dotfiles (both profiles) and agent-home, dotfiles `bake -n apply`, `bake lint` and `bake test`, agent-home `bake lint` and `bake dvc ping`, bakefile `bake lint`.

Open:

- Commit the three branches, land them, and run dotfiles CI.
- After CI passes, delete the old names: `DOTFILES_GLM_CODING_API_KEY` and `DOTFILES_AICLIENT2API_API_KEY` in both projects, and the three `AGENT_HOME_BAKE_DVC_AWS_*`.
- Notes on every renamed secret, with the rotation work.

### 2026-12-12: finish checks, old names deleted

- Fetches by the new names pass: dotfiles default and `ci` profiles, and agent-home's three R2 keys (checked by length, no values printed). bakefile has no `fnox.toml` now, so its fetch is not applicable.
- dotfiles `bake apply` (real run): 15 checks passed, Assert passed, tree clean. agent-home `bake dvc pull`: everything up to date; `bake dvc ping` passes.
- Before deleting, each old name matched its new name by hash (except `DOTFILES_AICLIENT2API_API_KEY`, which leaves Bitwarden by design), and no repo reads an old name. Deleted 7 entries: `DOTFILES_GLM_CODING_API_KEY` and `DOTFILES_AICLIENT2API_API_KEY` in `personal` and `ci`, and the three `AGENT_HOME_BAKE_DVC_AWS_*` in `personal`. Bitwarden now holds only `sc-…` names.
- After the deletion, every fetch and `bake dvc ping` pass again.
- dotfiles fresh-machine e2e on `main`, dispatched after the deletion, passed on macOS and Ubuntu (run 48956807720).
- Every box is ticked except notes. The owner cancelled them here and moved them to dotfiles-private's `.tracker/backlog/secret-rotation.md` (item 7), to write once the note's JSON shape is settled. Resolved.
