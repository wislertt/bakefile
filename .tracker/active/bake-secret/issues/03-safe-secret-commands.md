# 03: `get` is exact, `set` takes no value, `del` needs a key or `--all`

**What to build:** The command line of `bake secret` as the spec's "Commands" section describes it: exact output, masking in GitHub Actions, `set` by prompt or stdin, and `del --all`. The output of `list` is ticket 02's.

**Blocked by:** 02

**Shares files with 04:** the spec's "Order of the tickets" lists them and says who owns what. The second of the two to merge makes `get_seed_secrets()` mask what it returns, and tests it.

**Status:** resolved

`get`:

- [x] `get` prints each value from the spec's table unchanged, plus one newline, on a terminal, in a pipe and with `GITHUB_ACTIONS=true`.
- [x] A value with leading or trailing spaces, a tab or several lines comes out of a real fnox fetch unchanged.

Masking:

- [x] In GitHub Actions, each value read or fetched is masked on stderr, line by line, for the commands and for `get_secret()`. stdout holds the value only. Outside GitHub Actions no mask is written.
- [x] A run on a real GitHub runner, with a fake value, proves that `::add-mask::` on stderr is honoured: a later step prints the value and the log shows `***`. The same run covers a multi-line value and one with `%`. It uses a throwaway workflow on a branch, removed before the merge, and the debrief links the run. **If stderr is not honoured, stop and ask.**

`set` and `del`:

- [x] `set KEY` asks with a hidden prompt on a terminal and reads stdin without one. An empty value, or an empty stdin, fails at once, stores nothing, keeps the old value and exits 1.
- [x] `set KEY VALUE` exits 2, names both new forms, and repeats the value nowhere in stdout, stderr or the debug log, also when it starts with a dash.
- [x] The help of the group, `set`, `del` and `refresh` is the spec's wording. No help, output or docs text calls a typed key's value a cache.
- [x] `set` names the store that saved the value. For a fetched key it says that the remote is unchanged and that `bake secret refresh KEY` replaces the value. For a typed key it says that bake keeps no other copy. For a seed it also says "saved, not tested" and names `bake setup-fnox`.
- [x] `del` alone and `del KEY --all` exit 2 and delete nothing. `del --all` deletes every tracked entry, seeds included, says that only local copies are gone, and names each seed it deleted.
- [x] No text in bakelib tells the user to pass a value to `bake secret set`.

Tests and docs:

- [x] Tests added: one case per row of the spec's table, masks for one-line, multi-line and `%` values, stdout and stderr checked apart, both inputs of `set` and an empty one, the old form of `set`, the label for a typed, a fetched and a seed key, and the three forms of `del`.
- [x] The secrets page shows the new forms, the capture form `NAME="$(bake secret get KEY)" some-command`, masking, and the threat model in short. It recommends `SecretUtils`, the default with no setup, whose keyring may ask for a password, and describes `FnoxSpace` as opt-in (the maintainer reversed the earlier choice of `FnoxSpace`). It says that a program around a failed `get` still starts, with an empty value.

## Comments

- 2026-12-24, docs: the secrets page has the new `set` and `del`, which class to pick, and the threat model in short.
