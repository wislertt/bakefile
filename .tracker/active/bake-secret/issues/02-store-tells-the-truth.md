# 02: The store reports failed saves, failed deletes and unreadable entries

**What to build:** `set`, `del`, `refresh`, `list` and `setup-fnox` say what really happened to the store, and exit non-zero when their work failed. A null or an empty string is never stored. `get` and `get_secret()` still return a fetched value when the cache is broken, with a warning on stderr. The spec's "The store" section holds the rules, and its "Commands" section the output of `list`.

**Blocked by:** 01

**Status:** ready-for-agent

Saving and deleting:

- [ ] With no age key, a read-only file, broken TOML, or no `fnox` on PATH, `set` and `setup-fnox` show an error and exit 1, and print no success line.
- [ ] `set` succeeds only when every backend in the chain stored the value. Otherwise it shows one error naming each backend that failed and exits 1, as with no keyring. A test chain with two persistent backends, the first failing, covers it.
- [ ] The same failed write makes `set` exit 1 and lets `get` return the fetched value with a warning.
- [ ] `setup-fnox` reads each seed back from the file before it reports success. A save that only the in-memory layer took makes it exit 1.
- [ ] `del` on a store that refuses the write shows an error and exits 1. `del` of a tracked key with no entry exits 0.
- [ ] With `FNOX_PROFILE=ci`, a value or seed saved by one process is read by the next. A value cached in one profile is never returned, listed or deleted in another. `FNOX_PROFILE` unset, empty and `default` all mean the default table.

Reading:

- [ ] When the cache cannot be read or saved, or there is no keyring, `get` and `get_secret()` still fetch, return the value and warn on stderr, once per cause in a run. `get` exits 0 and its stdout holds the value only.
- [ ] When the store is unreadable and nothing can be fetched, the error gives the store's cause, not "not set".
- [ ] A fetch that returns a null or an empty string stores nothing, and the next `get` fetches again. `get` reports it as not found and exits 1. `get_secret()` returns what was fetched. A stored null or empty string from an older bake reads as no entry.
- [ ] After the age key was replaced, the error names both ways forward from the spec, and following the second one ends in a working `get`.
- [ ] The cache uses the bakebook's `fnox_age_key_file` when it is set.

`refresh`:

- [ ] A refresh whose fetch or save fails, or that fetches an empty string, keeps the old value.
- [ ] Any exception from a fetch function is caught: the output names its type and not its text, the other keys are still refreshed, and the exit code is 1. A bakelib error shows its reason. Ctrl-C still stops the command.
- [ ] The nothing-to-fetch rules for one key and for a bare `refresh` hold, typed keys included.

`list`:

- [ ] It names the namespace, then prints one line per secret, unwrapped, with each key labelled typed or fetched and the states of the spec.
- [ ] A stored seed is never called `cached`. It is `stored, not tested`, and `list` starts no fetch.
- [ ] On an unreadable store it marks the keys, gives the cause and the file once, and exits 1. A missing cache file still gives "not cached" or "not set" and exit 0.

All of it:

- [ ] No error message or debug line holds a stored or fetched value.
- [ ] Tests added: each cause above for each command it affects, the same rules on the keyring backend and with no keyring, a chained cache whose persistent layer fails while memory succeeds, both profiles in one file, a fetch function that raises with a known fake value in its text, and a debug log checked for a known fake value.
- [ ] The secrets page says what `list` shows, what an unreadable store looks like, that each fnox profile has its own cached values, and how to recover from a replaced age key.
