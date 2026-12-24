# 04: The seed secret stays with fnox, and `setup-fnox` replaces a rejected one

**What to build:** Only the fnox child that fetches a value receives the seed secret. A bakebook has one supported way to get it, and one to check that a secret resolves. `bake setup-fnox` tests the stored seed and asks for a new one only when the provider rejects it. Values reach fnox on stdin, and bake's entries stay out of `fnox exec` and `fnox export`. The spec's section "The seed secret and the fnox boundary" holds the rules.

**Blocked by:** 02

**Shares files with 03:** the spec's "Order of the tickets" lists them and says who owns what. The second of the two to merge makes `get_seed_secrets()` mask what it returns, and tests it.

**Status:** resolved

Reach of the seed:

- [x] After any secret command, and after building the vault, bake's own environment is unchanged. A child that is not a fnox fetch does not see a stored seed.
- [x] A secret from a provider that needs the seed resolves with the seed only in the store.
- [x] `get_seed_secrets()` follows the order in the spec, never prompts, and leaves out a seed that is not set.
- [x] `resolve_secret(key)` returns the value from the source, reads and writes no cache entry for that key, and raises a `SecretError` with the reason when it fails. For an expired seed the reason says so.

`setup-fnox`:

- [x] Each row of the spec's `setup-fnox` table holds, with its exit code. There is no `--replace`.
- [x] A stored seed that works is kept with one fetch and no question. A test of a stored seed uses that seed even when `BWS_ACCESS_TOKEN` is exported.
- [x] An exported seed is stored without asking, also over a different stored value and with no terminal. A rejected one is not stored, the old one stays, and the error names the variable.
- [x] No seed is reported as saved before it was tested, unless the line also says "not tested" and why.
- [x] Offline, a stored seed is kept, nothing is asked and the exit code is 0. A run of the real fnox against an unreachable server shows that it does not report `auth_failed` for this. If it does, stop and ask.
- [x] With several seeds, a rejection names them all. With no `fnox_secrets`, it says "not tested" and makes no call.
- [x] It exits 1 when a seed is still missing, rejected or cannot be read back from the file, no terminal included.
- [x] The setup-dev step still only reports a missing seed. It never asks and never tests.

Errors:

- [x] A rejected seed from the store gives an error naming `bake setup-fnox`, and doing so fixes it. A rejected seed from the environment gives an error naming the variable, `BWS_ACCESS_TOKEN` included.
- [x] `get` on a missing seed and `refresh` on any seed do not prompt, and name `bake setup-fnox`. `refresh` of a stored seed keeps the value, never says "refreshed", and exits 1. A bare `refresh` goes on to the other keys and does not fail for the seed. (Moved from ticket 02: today building the vault exports the stored seed, so its fetch function reads it back, `refresh` says "refreshed" and exits 0.)

The fnox boundary:

- [x] No value appears in the arguments of any fnox call. A value with quotes, a leading dash, several lines or a trailing newline is stored unchanged. bake's runner cannot feed stdin today, so extend it for this and keep its redaction.
- [x] `fnox exec` and `fnox export` leave out every entry bake writes, and `fnox get` still reads it. After `setup-fnox`, entries of the active profile stored without the flag are left out too, with the same value.

Tests and docs:

- [x] Tests added: the environment before and after, the environment and arguments and stdin each fnox call received, each source of a seed, each row of the `setup-fnox` table, both auth errors, `resolve_secret()` for a good and an expired seed, and storing older entries again.
- [x] The secrets page and the spaces page describe how `setup-fnox` tests a seed and the limits the spec lists, how to swap a seed that still works, both methods, and what `fnox exec` leaves out. No page says the seed is exported.

## Comments

- 2026-12-24, docs: both pages describe `setup-fnox`. They count `invalid_client` as a rejection, which this branch does not do yet.
