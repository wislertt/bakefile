# 13: Rename Bitwarden secrets to the naming pattern

Status: ready-for-agent

**What to build:** Every Bitwarden secret follows the spec's naming pattern, `sc-{env}-{issuer}-{scope}-{kind}`, and every `fnox.toml` that references one (bakefile, dotfiles, agent-home) uses the new name, with no read broken in between. First check the spec's "To verify before renaming secrets" facts. Then, per secret: create it under the new name with the same value and a note (purpose, users), switch the `fnox.toml` entries, check the read, and delete the old name. No value is ever printed. Writing to Bitwarden and to other repos needs the owner's go-ahead.

**Blocked by:** 02

- [ ] An hour or more after ticket 02's revokes, fetches in bakefile, dotfiles (both profiles) and agent-home still pass, and so does a dotfiles CI re-run
- [ ] The two secrets that held copies of the revoked tokens are deleted (`BWS_ACCESS_TOKEN_WISL` in `ci`, and the old Mac token's copy in `personal`)
- [ ] The three facts in the spec's "To verify" list are checked, and the spec records the results
- [ ] dotfiles' real values are `sc-p-…` in `personal`, its dummies are `sc-d-…` in `ci`, and its `ci` fnox profile overrides each secret's name
- [ ] agent-home's storage keys follow the pattern; bakefile's `REMOTE_TOKEN` entry is removed (its secret `PLAY_TOKEN` does not exist and nothing reads it)
- [ ] Every renamed secret has a note with its purpose and users
- [ ] `bake apply` in dotfiles, a DVC pull in agent-home, a fetch in bakefile, and dotfiles CI all pass after the rename
- [ ] No old name is left in Bitwarden or in any `fnox.toml`
