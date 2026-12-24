# 02: The store reports failed saves, failed deletes and unreadable entries

**What to build:** `set`, `del`, `refresh`, `list` and `setup-fnox` say what really happened to the store, and exit non-zero when their work failed. A null or an empty string is never stored. `get` and `get_secret()` still return a fetched value when the cache is broken, with a warning on stderr. The spec's "The store" section holds the rules, and its "Commands" section the output of `list`.

**Blocked by:** 01

**Status:** resolved

Saving and deleting:

- [x] With no age key, a read-only file, broken TOML, or no `fnox` on PATH, `set` and `setup-fnox` show an error and exit 1, and print no success line.
- [x] `set` succeeds only when every backend in the chain stored the value. Otherwise it shows one error naming each backend that failed and exits 1, as with no keyring. A test chain with two persistent backends, the first failing, covers it.
- [x] The same failed write makes `set` exit 1 and lets `get` return the fetched value with a warning.
- [x] `setup-fnox` reads each seed back from the file before it reports success. A save that only the in-memory layer took makes it exit 1.
- [x] `del` on a store that refuses the write shows an error and exits 1. `del` of a tracked key with no entry exits 0.
- [x] With `FNOX_PROFILE=ci`, a value or seed saved by one process is read by the next. A value cached in one profile is never returned, listed or deleted in another. `FNOX_PROFILE` unset, empty and `default` all mean the default table.

Reading:

- [x] When the cache cannot be read or saved, or there is no keyring, `get` and `get_secret()` still fetch, return the value and warn on stderr, once per cause in a run. `get` exits 0 and its stdout holds the value only. The exception is a default `fnox.local.toml` that is broken TOML or may not be read: fnox's own fetch loads it too, so `get` gives the cause and exits 1.
- [x] When the store is unreadable and nothing can be fetched, the error gives the store's cause, not "not set".
- [x] A fetch that returns a null or an empty string stores nothing, and the next `get` fetches again. `get` reports it as not found and exits 1. `get_secret()` returns what was fetched. A stored null or empty string from an older bake reads as no entry.
- [x] After the age key was replaced, the error names both ways forward from the spec, and following the second one ends in a working `get`.
- [x] The cache uses the bakebook's `fnox_age_key_file` when it is set.

`refresh`:

- [x] A refresh whose fetch or save fails, or that fetches an empty string, keeps the old value.
- [x] Any exception from a fetch function is caught: the output names its type and not its text, the other keys are still refreshed, and the exit code is 1. A bakelib error shows its reason. Ctrl-C still stops the command.
- [x] The nothing-to-fetch rules for one key and for a bare `refresh` hold, typed keys included. `refresh` of a stored seed moved to ticket 04.

`list`:

- [x] It names the namespace, then prints one line per secret, unwrapped, with each key labelled typed or fetched and the states of the spec.
- [x] A stored seed is never called `cached`. It is `stored, not tested`, and `list` starts no fetch.
- [x] On an unreadable store it marks the keys, gives the cause and the file once, and exits 1. A missing cache file still gives "not cached" or "not set" and exit 0.

All of it:

- [x] A save that cannot be read back leaves the store file as it was, also for a key with no entry. With the right age key, `set KEY` and `refresh KEY` replace a damaged entry.
- [x] Two bake processes that write at once never lose a write that reported success.
- [x] No error message or debug line holds a stored or fetched value.
- [x] Tests added: each cause above for each command it affects, the same rules on the keyring backend and with no keyring, a chained cache whose persistent layer fails while memory succeeds, both profiles in one file, a fetch function that raises with a known fake value in its text, and a debug log checked for a known fake value.
- [x] The secrets page says what `list` shows, what an unreadable store looks like, that each fnox profile has its own cached values, and how to recover from a replaced age key.

## Comments

- 2026-12-23, part A, investigation only (no code yet). Seen with the real fnox 1.54.0, a scratch `HOME`, a throwaway age key and fake values:
    - `fnox remove` of a missing entry exits 1 with `fnox::secret::not_found`, also when the file is read-only, the age key is gone, or only another profile has the entry. With no cache file it exits 1 with `fnox::config::not_found`. Both mean "no entry". A read-only file gives `fnox::config::write_failed` for an entry that exists, and broken TOML gives `fnox::config::invalid_toml`.
    - Below its first line, the `invalid_toml` error quotes lines of the cache file, so bake shows the first line only.
    - `fnox get KEY --no-defaults` reads only the active profile's table, and works for `FNOX_PROFILE` unset, empty and `default`. bake needs no table lookup of its own. A profile with no table yet gives `fnox::profile::not_found`, which also means "no entry".
    - `fnox set` exits 0 when the age key is missing or was replaced, since it encrypts to the recipients in the file. The next `fnox get` then fails with `identity_read_failed` or `decrypt_failed`. So a save must be read back before it counts as stored. `fnox get` took 36 ms.
    - With `FNOX_PROFILE=a,b`, `set` and `remove` are refused with `fnox::config::error`.
    - A `fnox.ci.toml` beside the cache file does not take the writes of profile `ci` when bake passes `-c <absolute path>`.
- 2026-12-23, read in the installed `keyring`: the macOS backend raises `PasswordDeleteError` for every failed delete, not only a missing entry. `KeyringCache.delete` treats all of them as a missing entry, so a refused delete passes as success.
- 2026-12-23, seen: `_serialize_entry` of a value that does not match the cached type makes pydantic print a warning holding the value (`input_value=987654321`).
- 2026-12-23, slice A1 (`cache.py` only), no box ticked because each still needs a fnox or command half. Done: a chained `set` or `delete` names every backend that failed, the keyring reports a refused delete, a failed save returns the fetched value with a warning, `refresh` no longer deletes first, and errors and debug lines from `cache.py` hold no value. Left: reading a fnox save back, `fnox remove` errors, profiles, null and empty values, the store's cause when nothing can be fetched, `refresh` over several keys, `list`, the secrets page.
- 2026-12-23, slice A1: `RefreshableCacheRegistry.delete_all` and `refresh_all` stop at the first key whose backend fails, now that the failure is raised, so a bare `del` or `refresh` leaves the later keys untouched.
- 2026-12-23, slice A1: after a failed save in `refresh`, the persistent backend keeps the old value, but the in-memory layer holds the new one until the process ends.
- 2026-12-23, slice 2 (the fnox store), proved with the real fnox 1.54.0 in `tests/integration/fixtures/bakelib/test_fnox_secrets.py`. With no age key and no cache file, `setup-fnox` makes the key and succeeds; it fails when the cache file still holds entries of the lost key.
- 2026-12-23, slice 2, half done:
    - Profiles: saving, reading and deleting hold, and so do unset, empty and `default`. `list` in another profile has no test yet.
    - `get` with an unreadable cache: the value, stdout and one warning per cause hold when the save fails too. When the read fails and the save works, there is no warning.
    - The store's cause when nothing can be fetched: holds for `get` and `get_secret()` on the fnox store. `refresh` does not give it yet, and the keyring backend has no test for it.
    - Null and empty values, the `refresh` and `list` boxes, and the secrets page are open. A bare `del` still stops at the first key that fails.
- 2026-12-23, parts joined. bake now takes the code from fnox's `Error:` line, whatever stands around it, and unsets `NO_GRAPHICS` for fnox, which would leave the code out of that line. Proved with the real fnox 1.54.0, with and without `FORCE_HYPERLINK=1`. Two boxes are open:
    - "keeps the old value": a `refresh` whose save fails because the age key is missing exits 1, but fnox has already written the new value over the old one. With the old age key back, `get` returns the new value (seen). Refusing the write before fnox runs would keep the old value; the spec does not say how. A failed save also leaves the new value in the in-memory layer until the process ends.
    - "nothing-to-fetch": `refresh` of a stored seed saves the same value again, says "refreshed" and exits 0 (seen), because building the vault exports the seed and its fetch function then reads it from the environment. Ticket 04's box on `refresh` of a seed covers it.
- 2026-12-23, review fixes of the fnox store, proved with the real fnox 1.54.0. A `set` or `refresh` that cannot decrypt the stored entry is refused before fnox writes, so with the old age key back `get` returns the old value. The in-memory layer drops an unsaved value too, after a failed `set` as well as a failed `refresh`, so the "keeps the old value" box holds.
- 2026-12-23, fix branches joined, proved with the real fnox 1.54.0. The last two boxes are ticked:
    - "keeps the old value": with the age key missing, `refresh` exits 1. The same process returns the old value when it had saved that value itself, and also once the key is back. The next process returns it too. The new test fails when either `b67aa600` or `c52b39dc` is undone.
    - "nothing-to-fetch": holds for every key but a stored seed, whose case is now in ticket 04's box on `refresh` of a seed.
    - A value read from the file is not copied into the memory layer. While the key is still missing, a later `get` in that process therefore fetches again and returns the remote value with a warning, as the "Reading" boxes say.
- 2026-12-23, second round of review fixes:
    - A fetch function that calls `sys.exit()` or raises typer's `Exit` is a failed fetch in `get_secret()` too, not only in `get` and `refresh`.
    - A damaged entry names `bake secret del KEY`. A bare `refresh` gives a cause that several keys share once.
    - Open: `set` of a key with no entry still leaves an unreadable entry behind when the age key is lost, a damaged entry cannot be saved over, and two bake processes that write at once can lose a value. The fix adds more code than it removes, so it waits for a decision.
- 2026-12-23, those three are fixed, proved with the real fnox 1.54.0. A save now writes a copy, reads it back and swaps it in, under a lock that `del` takes too. The two-process test fails without the lock. A store linked to another filesystem is refused, seen once by hand on a mounted disk image. The spec lists the known limits, among them that a `fnox set` run by hand ignores the lock.
