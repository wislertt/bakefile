# 02: Set up the Bitwarden layout

Status: resolved

**What to build:** Bring Bitwarden Secrets Manager to the layout the spec describes under "Bitwarden layout", starting from today's `personal` and `personal-dev` projects, so later work and the dotfiles rotator have somewhere to read and write. Secret names stay as they are here; ticket 13 renames them. No repo other than dotfiles needs CI's seed secret in GitHub yet; that waits for e2e (P4) and the dotfiles rotator.

**Blocked by:** None (can start immediately)

- [x] `personal-dev` is renamed to `ci`; `personal` stays; the third project and machine account stay spare
- [x] Machine account `ci` has read on `ci` only; machine account `personal` has read, write on `ci` and `personal`
- [x] A new `ci` token with an expiry is stored in `personal` as `sc-p-bws-ci-access-token`, with its expiry in the note
- [x] dotfiles' `development` Environment secret `BWS_ACCESS_TOKEN` holds the new `ci` token, and dotfiles CI passes with it
- [x] dotfiles' local `ci` profile caches the new `ci` token (`FNOX_PROFILE=ci bake secret set FNOX_BWS_ACCESS_TOKEN`), and a fetch from `ci` works
- [x] A new `personal` token with an expiry is cached by `bake secret del FNOX_BWS_ACCESS_TOKEN` then `bake setup-fnox`, and a fetch from `personal` works
- [x] dotfiles' `fnox.toml` resolves with both project IDs after the rename
- [x] The new `personal` token is stored in `personal` as `sc-p-bws-personal-access-token`, with its expiry in the note
- [x] The old tokens are revoked once both fetches work

Moved to ticket 13 (agent work, no human step): deleting the two secrets that held copies of the revoked tokens, and the re-check an hour after the revoke.
