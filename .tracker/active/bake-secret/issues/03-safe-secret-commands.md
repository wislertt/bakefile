# 03: `get` is exact and guarded, `set` takes no value, `del` needs a key or `--all`

**What to build:** The command line of `bake secret` as the spec's "Commands" section describes it: exact output, masking in GitHub Actions, the agent guard with `--reveal`, `set` by prompt or stdin, and `del --all`. The output of `list` is ticket 02's.

**Blocked by:** 02

**Shares files with 04:** the spec's "Order of the tickets" lists them and says who owns what. The second of the two to merge makes `get_seed_secrets()` mask what it returns, and tests it.

**Status:** ready-for-agent

`get`:

- [ ] `get` prints each value from the spec's table unchanged, plus one newline, on a terminal, in a pipe and with `GITHUB_ACTIONS=true`.
- [ ] A value with leading or trailing spaces, a tab or several lines comes out of a real fnox fetch unchanged.

Masking:

- [ ] In GitHub Actions, each value read or fetched is masked on stderr, line by line, for the commands and for `get_secret()`. stdout holds the value only. Outside GitHub Actions no mask is written.
- [ ] A run on a real GitHub runner, with a fake value, proves that `::add-mask::` on stderr is honoured: a later step prints the value and the log shows `***`. The same run covers a multi-line value and one with `%`. It uses a throwaway workflow on a branch, removed before the merge, and the debrief links the run. **If stderr is not honoured, stop and ask.**

Agent guard:

- [ ] With a detected variable set, `get` without `--reveal` exits 1, and reads, prompts for and fetches nothing. With `--reveal` it prints the value. For a person both forms print it.
- [ ] The refusal shows `NAME="$(bake secret get KEY --reveal)" some-command` with the real key, and no form that passes a value as an argument.
- [ ] `CLAUDECODE` and `AI_AGENT` are detected. The markers of the other agent tools the maintainer runs, Codex first, were looked up in each tool's docs or source. Each confirmed one is added, and the debrief names the source, and the tools where none was found. When the list of tools is not clear, ask.

`set` and `del`:

- [ ] `set KEY` asks with a hidden prompt on a terminal and reads stdin without one. An empty value, or an empty stdin, fails at once, stores nothing, keeps the old value and exits 1.
- [ ] `set KEY VALUE` exits 2, names both new forms, and repeats the value nowhere in stdout, stderr or the debug log, also when it starts with a dash.
- [ ] `set` says "until `bake secret refresh KEY`" only for a fetched key. For a seed it says "saved, not tested" and names `bake setup-fnox`.
- [ ] `del` alone and `del KEY --all` exit 2 and delete nothing. `del --all` deletes every tracked entry, seeds included.
- [ ] No text in bakelib tells the user to pass a value to `bake secret set`.

Tests and docs:

- [ ] Tests added: one case per row of the spec's table, masks for one-line, multi-line and `%` values, stdout and stderr checked apart, the guard for each variable set, empty and absent, both inputs of `set` and an empty one, the old form of `set`, the label for a typed, a fetched and a seed key, and the three forms of `del`.
- [ ] The secrets page shows the new forms, `--reveal`, masking, and the threat model in short. It says that a program around a refused or failed `get` still starts, with an empty value.
