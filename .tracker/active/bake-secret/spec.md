# `bake secret` tells the truth and gets simpler

Status: ready-for-agent

Approved by the maintainer on 2026-12-23, after a security review, a usability review with each finding reproduced, and a survey of every repo that uses it. Updated the same day with the maintainer's choices from a prototype, and with what broke when each consumer's usage was run against that prototype. One release to main, built by the four tickets in `issues/`. Breaking changes need no alias.

Facts marked "seen" below were reproduced with fake values, on bakefile `71900eb0` or the prototype, and fnox 1.54.0.

## Problem Statement

`bake secret` reports work it did not do, changes the values it prints, and spreads secrets further than it needs to. A bakebook that uses it also has to write more code than its data.

It hides failures:

- With no age key, a read-only cache file, broken TOML or no `fnox` on PATH, `bake secret set` prints "✓ Secret 'PLAIN' set." and exits 0. `bake setup-fnox` prints "cached" and exits 0 (seen).
- `bake secret del` on a read-only file prints "deleted", exits 0, and the entry stays (seen).
- When the store cannot be read, `bake secret list` says "not cached" and exits 0 (seen).
- With an expired seed secret, the error says to run `bake setup-fnox`, which asks nothing and says "cached". `bake secret refresh` on the seed says "refreshed" and stores the old value again (seen).
- When the age key was replaced, `setup-fnox` asks for the seed and says "cached", but the cache file still names the old key, so nothing can be read back (seen).
- A fetch that returned nothing is stored as a null. `list` then says "cached", `get` says not found, and no later `get` fetches again (seen).
- A fetch that returned an empty string, as a dry run may, is stored too, and a later real run reads the empty value (seen).
- `bake secret refresh` stops with a traceback at the first fetch function that raises its own error, and skips the other keys (seen).

It changes values. `bake secret get` prints through rich:

| Stored            | Printed                       |
| ----------------- | ----------------------------- |
| `[red]x[/red]`    | `x`                           |
| `[abc]`           | an empty line                 |
| `a[/x]b`          | a `MarkupError`, exit 1       |
| `a:smile:b`       | an emoji                      |
| a tab             | spaces                        |
| JSON, URL, digits | ANSI codes, in GitHub Actions |

It spreads secrets:

- The value of `bake secret set KEY VALUE` lands in shell history and an agent's transcript. bake then puts it on the command line of `fnox set`, as it does for every value it caches.
- The seed secret is written into bake's own environment, so mise, uv, brew, dvc and every other child inherits it. That token can read and write every Bitwarden project it covers.
- `fnox exec` and `fnox export` hand out bake's cache entries, the seed included (seen).
- Nothing masks a fetched value in GitHub Actions logs.

Bare `bake secret del` deletes every stored secret without asking (seen).

A bakebook declares its seed secrets as data, but its other secrets need a method override, a type parameter and a cast.

## Solution

Every command says what happened, and exits non-zero when it did not do its job. `get` prints the stored value and nothing else. Values travel by hidden prompt, stdin and child environments, never by command line. A bakebook lists its secrets and seeds as data.

What a bakebook writes before:

```python
class MyBakebook(FnoxSpace[str | None]):
    fnox_seed_secrets: ClassVar[Mapping[str, str]] = {
        "FNOX_BWS_ACCESS_TOKEN": "Bitwarden access token",
    }

    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (
            *super().get_secret_fetch_fns(),
            *(cast("FetchFn[str | None]", FnoxFetchFn(key)) for key in SECRET_KEYS),
        )
```

And after:

```python
class MyBakebook(FnoxSpace):
    fnox_secrets = ("CLAUDE_GLM_AUTH_TOKEN",)
    fnox_seed_secrets = {"FNOX_BWS_ACCESS_TOKEN": "Bitwarden access token"}
```

## Threat model

**Who**: one user, the AI agents that run as that user, and CI. All of them can already run any command the user can. Guards are therefore sized to accidents: a value that lands in a transcript, a log, a process list, a shell history or an unrelated child process. They do not hold against someone who means to get the value.

**Parallel fetches**: a thread of a bare `refresh` only fetches. Reading the seeds, masking, saving and the result rows stay in the main thread.

**Hostile environments covered**. In each, bake gives the right value or a clear error, never a false success:

- Environment variables: a stale token in the shell, a seed under the provider's other name (`BWS_ACCESS_TOKEN`), `FNOX_PROFILE`, and `GITHUB_ACTIONS`.
- An age key that is missing, or replaced since the cache was written.
- A cache file that is broken TOML, holds damaged ciphertext or foreign content, or is read-only.
- A machine with no keyring.
- `fnox` missing from PATH.
- No network, or a provider that is down.
- No terminal, and an empty stdin.
- A fetch function that raises any exception.

**Not covered**:

- Another process of the same user, which can read the age key, the keyring and any child's environment.
- A value an agent prints with a bare `bake secret get KEY`, which stays in its transcript. This is accepted: a flag would not stop an agent that adds it, and `bake secret list` answers "is it stored" without a value. The docs show the capture form, `NAME="$(bake secret get KEY)" some-command`.
- The program around a failed `get`: in `NAME="$(bake secret get KEY)" some-command` the shell still starts `some-command`, with an empty value, also under `set -e` (seen). bake cannot stop it.
- A value the user types after `bake secret set KEY`. bake refuses it without repeating it, but the shell history already has it.
- A seed the user exports in the shell: bake's children inherit it, as they inherit the rest of that environment.
- A keyring backend the user configured to store nothing.
- Values in debug output of the wrapped tools.
- A fetched secret that GitHub Actions prints before bake has fetched it.
- What "Out of Scope" lists.

## User Stories

1. As a user, I want a failed `set` to show an error and exit non-zero, so that I don't believe a secret is stored when it is not.
2. As a user, I want a failed `del` to say the entry is still there, so that I don't leave a secret behind.
3. As a user, I want `setup-fnox` to fail when a seed secret did not get stored, so that a script stops there.
4. As a user, I want a failed `refresh` to keep the old value, so that I don't lose a working secret.
5. As a user, I want `list` to say that the store cannot be read, and why, so that I fix the cause and don't type every secret again.
6. As a user with a replaced age key, I want an error that names the way forward, so that I'm not stuck.
7. As a user, I want a fetch that returned nothing to be tried again next time, so that a secret added later is found.
8. As a script author, I want `get` to print the exact value, so that `$(bake secret get KEY)` works for every value.
9. As a CI author, I want `get` to print no colour codes in GitHub Actions, so that a token authenticates.
10. As a CI author, I want fetched values masked in the log, so that a later step cannot print them by accident.
11. As a CI author on a runner with no age key or keyring, I want a fetched value even when it cannot be cached, so that my job still runs.
12. As a user, I want `set KEY` to ask with a hidden prompt, so that the value is not in my shell history.
13. As a script author, I want `set KEY` to read stdin when there is no terminal, so that I can pipe a value in.
14. As a user, I want `del` with no key to be an error, so that a slip does not delete everything.
15. As a user, I want `del --all` to delete everything, so that I can start clean on purpose.
16. As a user, I want the seed secret to reach only fnox, so that a package's build script cannot read it.
17. As a bakebook author, I want a supported way to get a seed secret, so that a command of mine can call the provider directly.
18. As a user with an expired seed, I want `setup-fnox` to notice and ask for a new one, so that I need no flag and no `del` first.
19. As a user with an expired seed, I want the error to name that command, or the environment variable that holds the stale token, so that following it works.
20. As a user, I want `fnox exec` to leave out bake's cache entries, so that a program does not receive the seed.
21. As a user with entries stored by an older bake, I want `setup-fnox` to fix them, so that I need no migration.
22. As a bakebook author, I want to list my secrets as data, so that I write no method, type parameter or cast.
23. As a library user, I want failures as exceptions of bakelib's own types, so that I can catch them instead of patching the console.
24. As a maintainer, I want the unused hooks and wrappers gone, so that there is one way to do each thing.
25. As a user offline, I want `setup-fnox` to keep my seed, so that a network failure does not cost me a good one.
26. As a user, I want `list` to say which secrets I typed and which are fetched, so that I know what `refresh` can replace.
27. As a user of `FNOX_PROFILE`, I want each profile to keep its own cached values, so that one profile never reads another's.
28. As a bakebook author, I want a failed secret in my own command to show one error, so that my users see no traceback.
29. As a bakebook author who still sets a removed attribute, I want an error naming the replacement, so that a test does not start writing to the real keyring.

## Implementation Decisions

### Classes

- `SecretUtils` and `FnoxSpace` lose their type parameter. One still written, as in `FnoxSpace[str]`, raises a `BakebookError` that says to remove it. A tracked secret's value is `str | None`.
- `FnoxSpace` gains `fnox_secrets`, a tuple of fnox key names, next to `fnox_seed_secrets`. Both are plain class attributes, and a subclass's value replaces its parent's.
- `get_secret_fetch_fns()` stays, for a bakebook whose secrets do not come from fnox. `get_secret_namespace()`, `get_secret()` and `vault()` stay.
- `FnoxSpace` picks its cache backend through one private method that builds the registry. The class attribute for the registry class goes, and so do the two registry subclasses that existed only to fill it.
- These also go: the hooks that wrap a fetch function and set up the vault, `set_secret`, `del_secret`, `refresh_secret`, `NullCache`, `upsert_cache`, and the fnox fetch function's `profile` and `seed_secrets` fields. No surveyed repo's own code uses them. Two test suites replace the registry class.
- A class that still sets `_cache_registry_cls` raises a `BakebookError` when it is defined. Ignored silently, a test that used it to stay in memory writes to the real keyring (seen). The error names the replacements: mix in `FnoxSpace` to store with fnox, and set `PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring` to keep tests off the keyring.
- These stay because a work library uses them: `RefreshableCacheRegistry`, `MemoryCache`, `ensure_cache`, TTL, `acatch_refresh`, `FetchFn`, and the keyring backend.
- `SecretUtils` gets no `__init__` of its own, so the workaround in the base Space for it goes too.
- Library code raises bakelib's own error types, and prints no error and exits nowhere. They share one base, `SecretError`, which is a `ClickException`: bake shows it as one error with exit 1, also from a user's own command, with no traceback. `FetchDeclinedError` derives from it too. `RefreshNeededError` stays as it is, since callers raise it.
- `_assert_age_key` raises when the key is missing, so `check-setup-dev` then exits 1. Today it prints an error and exits 0.
- `DvcSpace._remote_env` returns None when a secret cannot be fetched, so `dvc check` goes on local-only with its "remote check skipped" note. A command that needs the remote, such as `dvc ping`, fails with the error.
- An error message or a log line never holds a value: a debug line about a failed read or write names the exception's type, not its text, because a validation error can quote its input.

### The store

**Reading**

- A read has three outcomes: a value, no entry, or an unreadable store. A missing cache file is "no entry". "Unreadable" covers a failed decrypt, a missing or replaced age key, a fnox store that bake refuses (see "Which fnox store bake accepts"), an entry that is not in bake's format, a missing `fnox`, and a missing keyring.
- **No value**: a null or an empty string. Neither is ever stored, in any backend, and one stored by an older bake reads as "no entry". `get_secret()` still returns what the fetch function returned, so a caller whose dry run fetches `""` keeps working. The `get` command reports it as not found, exit 1. `bake secret set` and the hidden prompts also refuse a value of only whitespace, but a fetched one is kept.
- **An unreadable store does not stop a fetch**, in `get_secret()` as well as `get`, with the one exception below. When a value was fetched but the cache could not be read or saved, bake warns on stderr, once per cause in a run, and gives the caller the value. A CI runner with no age key or keyring works that way today.
- **A local file bake refuses stops every fetch**: `fnox get` loads `fnox.local.toml` and `.fnox.local.toml` itself, from the project and every parent folder, wherever the store is. bake checks each one first. A hand-written one, one that git tracks, a broken one or one that may not be read stops the fetch before fnox loads it. `get` and `get_secret()` then give the cause and the file, and `get` exits 1.
- When the store is unreadable and there is nothing to fetch from, the error gives the store's cause, not "not set".
- The cache uses the bakebook's `fnox_age_key_file` when that is set. Today the setup steps use it and the cache does not.

**Which fnox store bake accepts**: bake checks the file before each fnox call on it, and refuses it with an error. The error names the file and the reason, and says to delete the file and run `bake setup-fnox`. For a file bake did not write, it also says to move hand-written content to `fnox.toml` first. A refused file is left as it was.

- Accepted: one provider, `bake-cache-age`, of type `age` with one key file and one recipient, and nothing else in it. Entries sit in `[secrets]` or `[profiles.<name>.secrets]`. Each has that provider, a value, and either `env = false` or no `env` field, which is how the last release wrote it (tested with the real fnox). A missing or empty file is "no entry".
- Refused, whatever it holds: a file git tracks, or a link to one. A tracked path whose file is missing or empty refuses a save only. The error also names `git rm --cached`.
- Refused: broken TOML, and any other field, provider, provider type or top-level table. A provider can hold a command that fnox runs.
- Refused: a store whose key file is not the current one, whose recipient is not the current age key's, or whose age key is missing. This error says to restore the old age key or set `fnox_age_key_file` back, or to delete the file.
- A read gives fnox the text bake checked, on stdin. Windows has no path for stdin, so fnox opens the file there. A save checks the copy again after fnox wrote it, before the copy replaces the file.

**Writing**

- Whether `set` works depends on the backends, never on whether the key has a source. A write succeeds only when every backend in the chain stored it. It tries them all, then raises one error that names each backend that failed. Otherwise a failed earlier backend could still return its old value after a reported success.
- `set` has no flag to accept a partial save: no chain has two persistent backends today. Python code that accepts one catches `SecretError`.
- A delete that fails in a persistent backend raises, even when the in-memory layer took it.
- `ChainedCache.set` raises that error. Only the fetch path catches it and warns, so `get` and `get_secret()` still return the fetched value while `set` exits 1.
- Backends try to write and report; none declares in advance whether it can.
- Accepted: `keyring.backends.null.Keyring` drops every write without an error, so `set` reports success under it. Only a test that selects it by name gets it; a machine with no keyring raises.
- Deleting an entry that does not exist is not an error. Any other failure is. `fnox remove` reports a missing entry as `fnox::secret::not_found`, exit 1 (seen).

**Profiles**: bake reads, writes and deletes only in the table of the active fnox profile: `[secrets]` with no `FNOX_PROFILE` or with `default`, else `[profiles.<name>.secrets]`, which is where fnox writes (seen). bake reads with `fnox get --no-defaults`, because without that flag fnox falls back to the default profile's entry and would return another profile's value (seen). A seed is therefore stored once per profile.

**Refreshing**

- A refresh saves over the old entry instead of deleting it first.
- A refresh that has nothing to fetch from keeps the stored value and says so. That means a typed key, a fetch that returned no value, or a prompt with no terminal. With a named key it exits 1. A bare `refresh` goes on to the other keys and does not fail for it.
- A fetch or save that failed keeps the old value. The fnox store saves to a copy beside the file, reads the entry back from the copy, and only then replaces the file with it. A save that does not read back leaves the file as it was, whether or not the key had an entry. With the right age key, a save replaces a damaged entry, or one that is not in bake's format. `refresh` catches any exception a fetch function raises, goes on to the other keys, and exits 1 at the end. It prints the reason of a bakelib error, and only the type's name for any other exception, whose text may hold a value. Ctrl-C still stops it. A fetch function that exits, `sys.exit(0)` included, is a failed fetch in every command and in `get_secret()`.
- A bare `refresh` of several keys first checks each key and reads the seeds, then fetches every `FnoxFetchFn` and `DeclaredFnoxFetchFn` key at the same time, at most 4 at once, each with a live row. The row of a finished fetch stays, saying `fetched`, until the saves. Seeds that several keys share are read once, also when that read fails: each of those keys then fails with that reason and a time. Then it saves one key at a time, in the usual order, and fetches every other key at its turn, so a prompt never shows beside a live row. One failure does not stop the others. Ctrl-C during the checks or the parallel fetches kills the fetches, also when `refresh` runs inside a parallel step, and saves nothing. Every key then gets a row, in the usual order: `interrupted` for a fetched one, one not tried yet and one not fetched through fnox too, the usual row for a key with nothing to fetch, which is checked before the fetches, and the error for a key refused by its check. The total ends in `nothing saved`. Ctrl-C during the saves gives the keys left the same rows, and the total counts the saved ones as refreshed and names a key whose save it stopped: `KEY may have been saved`. Inside a parallel step too, no other save starts after Ctrl-C: bake checks for it before each save, never in the middle of one. After a failed save the total does not say `nothing saved`, since one of several stores may have taken the value. The exit code is 130. Off a terminal and in CI there is no animation: the start rows of these keys print when the fetches start, and their result rows during the saves. `refresh KEY` and `refresh -n` do not use threads, and the registry's `refresh_all()` stays one at a time.
- Several `fnox` runs side by side are safe (source read, not run): in fnox 1.54.0, `get --no-daemon` with the `bws` provider writes nothing itself, and `bws` 2.1.0 keeps one encrypted login state file per token and logs in again when it cannot read it.

**Replaced age key**: bake compares the store's recipient with the age key before it calls fnox. The error for a missing, moved or replaced key, or a failed decrypt, names the cache file, and says to restore the old age key, or to delete the file and run `bake setup-fnox`. For when only one entry is damaged, it also names `bake secret set KEY` and `bake secret refresh KEY`, which replace the entry, and `bake secret del KEY`, which deletes it. bake does not delete the file: the file may hold values that were typed in, and the old key may come back.

**Typed and fetched keys**: a key is "typed" when it has no remote source: a seed, or a key whose fetch function returns nothing by design (`NullFetchFn`) or asks the user (`UserInputFetchFn`). Every other key is "fetched".

### Commands

| Command                | After                                                                                                                   |
| ---------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| `list`                 | Prints one line per secret. Exits 1 on an unreadable store. See below.                                                  |
| `get KEY`              | Writes the value and one newline straight to stdout, past rich, whoever runs it.                                        |
| `set KEY`              | Hidden prompt on a terminal, else stdin minus one final newline. An empty or whitespace-only value is an error, exit 1. |
| `set KEY VALUE`        | Usage error, exit 2, that does not repeat the value.                                                                    |
| `del KEY`              | Deletes one entry, or says that the store holds none, exit 0.                                                           |
| `del`, `del KEY --all` | Usage error, exit 2.                                                                                                    |
| `del --all`            | Deletes every tracked entry, seeds included, as ADR 0003 makes a seed a tracked secret like any other.                  |
| `refresh [KEY]`        | As under "The store".                                                                                                   |

`list` prints, for example:

```text
✓ CLAUDE_GLM_AUTH_TOKEN  saved on this machine
✓ FNOX_BWS_ACCESS_TOKEN  saved on this machine, set by you
- OTHER_TOKEN            not saved yet, bake fetches it on first use
```

- **`list` states**: a fetched key is `saved on this machine` or `not saved yet, bake fetches it on first use`. The first does not say whether the value was fetched or set by the user, since bake does not record it. A typed key, a seed included, is `saved on this machine, set by you`. With no value, a key bake asks for is `not saved yet, bake asks you for it on first use`, or `not saved yet, bake takes it from the environment on first use` when the variable named after it is exported, and any other typed key is `not saved`, with the command that saves it. `list` makes no network call, so it never vouches for a seed, and the docs say so. A seed set in the environment is shown as coming from there, with the variable's name. A key in an unreadable store is `cannot be read`. The causes of an unreadable store go under the last `✗` key. When no key row is `✗`, the store gets its own `✗` row with the causes under it. Each cause and the file are named once, and `list` exits 1.
- **Names and help**: the names `set`, `del` and `refresh` stay, and the wording says that they act on this machine. A name with "cache" in it was rejected: a typed key has no other copy, and `del` and `refresh` are just as local as `set`. The help texts are:
    - group: "Secrets saved on this machine. bake never changes a remote."
    - `set`: "Save a value on this machine only. The remote is never changed."
    - `del`: "Delete from this machine's store. The remote is never changed."
    - `refresh`: "Fetch again from the remote and replace the local copy."
- **`del` result**: one row per key, as in "✓ KEY deleted from fnox.local.toml on this machine" or "- KEY not saved in fnox.local.toml". A deleted seed gets a warning row, with `bake setup-fnox` named once as the way to save it again. When the stored entry of any key, seed or not, could not be read before the delete, its row says "may have been deleted from fnox.local.toml on this machine". In GitHub Actions, one `::warning::` annotation replaces the seed rows.
- **`del --all` result**: ends with a total that counts each outcome and names the namespace, then "No remote was changed." When a key fails, its row says "not deleted" with its own reason below, the total has the `✗` mark and counts it, and the other rows still say what became of their keys. The dry run names the namespace too.
- **`refresh` result**: one row per key, then, for a bare `refresh`, a total that counts each outcome, as in "✗ refresh 1 refreshed, 1 kept, 1 failed 1.2s". The rows are "✓ KEY refreshed", "✗ KEY failed 2.3s" (the time of the whole attempt: the store check, any wait for a keyring password, the fetch and the save; no time when the fetch never ran), and for a key with nothing to fetch "! KEY kept, nothing fetched", "- KEY not refreshed, nothing saved" or, with an unreadable store, "! KEY not refreshed". Each failed key always shows its own reason. Advice and each command to copy print once, the commands after the total, under "To see why, run:". A bare `refresh` exits 1 only when a key failed. `refresh KEY` with nothing to fetch prints "✗ KEY not refreshed" and exits 1.
- **Dry run of `set`, `del` and `refresh`**: a planned change is a row on stdout, with a blue mark, as in "● KEY would save in fnox.local.toml on this machine" or "● KEY would refresh in fnox.local.toml on this machine". The kept and not refreshed rows of `refresh` go to stderr. One that fails prints what the real run prints, on stderr.
- **Unusable store**: `set`, `del` and `refresh` check the store as a whole before they ask or fetch, and `bake -n` makes the same check. With a broken or refused store file, a lost age key, a locked keyring or no `fnox` on `PATH`, both exit 1 with the same error. `del` needs no `fnox` when there is no store file. `refresh` also checks the config files that fnox would load, so a refused `fnox.local.toml` in a parent folder stops it and its dry run. One damaged entry passes, since these commands repair it. `bake -n secret get` fails only where the real `get` stops before it fetches (nothing to fetch, no `fnox`, a refused config file), since an unreadable store does not stop a fetch.
- **`refresh` of an unset key with nothing to fetch**: the error also names `bake secret set KEY`, as `get` does.
- **`set` result**: names the store, as in the row "✓ KEY saved in fnox.local.toml on this machine" or "... in the system keyring on this machine". Under it, for a fetched key, it adds: "The remote is unchanged; `bake secret refresh KEY` replaces this value with the remote one." For a typed key it adds "bake keeps no other copy." instead, since refresh cannot replace it. For a seed it also says "saved, not tested" and names `bake setup-fnox` as the test.
- **Old `set` form**: the refusal says to run `bake secret set KEY` or to pipe the value in. It holds for a value that starts with a dash too, which the parser would otherwise quote as an unknown option.

- **Spinner of `get`**: while a fetch from fnox runs, `get` shows a spinner on stderr, only on a live terminal. It clears before the value or the error prints and leaves no row. Ctrl-C leaves `✗ KEY interrupted` with the time on stderr, also off a terminal and at a prompt, and exits 130. Ctrl-D at a prompt leaves no such row and exits 1, as in `refresh KEY`. Elsewhere, and for a fetch function that may ask a question, `get` prints only the value. With debug logs on (`-vvv`), a log line can leave a spinner frame on screen. This is accepted, since only a user who is debugging sees it.
- **Exact value**: the fnox fetch function drops only the one newline `fnox get` adds. Today it strips all surrounding whitespace.
- **Masking**: in GitHub Actions, a value is masked whenever a tracked secret or a seed is read or fetched, by a command or by `get_secret()`. `del` is the exception: it only checks that the entry exists and never prints the value. The mask command goes to **stderr**. The existing console helper writes it to stdout, where `$(bake secret get KEY)` would capture it as part of the value. Each non-empty line of a value gets its own mask, and `%` is written as `%25`, because the runner decodes it.
- **Hints**: every bakelib text that says `bake secret set KEY <value>` changes to `bake secret set KEY`, DvcSpace's included.

### The seed secret and the fnox boundary

**Reach**

- bake never writes a seed into its own environment. It adds the seeds to the environment of the fnox child that fetches a value, and to no other child. A cache read or write needs none.
- `FnoxSpace` gets one accessor, `get_seed_secrets()`. It returns each seed that is set, by name. For each it looks at the seed's own variable, then the provider's fallback name, then the store: the order fnox itself uses, where the environment wins. A bakebook that declares the fallback name itself as a seed is refused when its class is made, since fnox prefers the other variable, and the error names that one. It never prompts. The helper that runs fnox takes an environment, so a bakebook can pass the result on.
- `FnoxSpace` gets `resolve_secret(key)`: it fetches the value through fnox with the seeds, past the cache and without storing it, and raises a `SecretError` with the reason when that fails, an expired seed for one. An empty value raises too: it is "no value", which `get` reports as not found. `setup-fnox` does not test a seed with it: it makes the same fetch, but an empty value passes, since it still proves that the provider accepted the seed.
- bake passes a value to `fnox set` on stdin. fnox trims the whitespace around what it reads there (`fnox set --help`, 1.54.0). bake sends JSON, so a value's own whitespace sits inside quotes and is stored unchanged.
- bake stores its entries with `--env false`. `fnox get` still reads them, and `fnox exec` and `fnox export` leave them out (seen). `fnox export --all` still shows them.

**`bake setup-fnox`**

There is no `--replace` flag. For the declared seeds, it does this:

| Seed                                   | What happens                                                                                                |
| -------------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| Exported under its own name            | Used without asking. Tested, then stored, also over a different stored one.                                 |
| Stored, and the test passes            | Kept, nothing asked.                                                                                        |
| Stored, and Bitwarden rejects it       | Asks for a new one, hidden. The new one is tested, then stored. Empty input keeps the old one, and exits 1. |
| Missing                                | Asks for it, hidden. Tested, then stored.                                                                   |
| Any, and the test could not be made    | Not a rejection: nothing more is asked, and it warns "not tested" with the reason. See the rule below.      |
| Exported or pasted, and it is rejected | Not stored, the old one stays, exit 1. For an exported one the error names the variable.                    |
| Must be asked for, with no terminal    | Exit 1.                                                                                                     |

- **The test** is one fetch of the first key in `fnox_secrets`, its value thrown away, with the candidate seeds passed under their own names, so that `BWS_ACCESS_TOKEN` in the shell does not answer for a stored seed. A replaced seed costs a second one.
- **An untested exported seed never replaces a different stored one.** That covers a provider that is down, another declared seed that is missing, and an empty `fnox_secrets`. The stored seed stays, and bake says that the exported one was not tested and not saved, and that `bake secret set` with the seed's name replaces it. With nothing stored, the untested seed is stored. A seed pasted after the stored one was rejected replaces it, tested or not.
- **Its limits**, which the docs state: it is one network call. It cannot tell several seeds apart, so on a rejection it names them all and asks again for each one that came from the store. It proves nothing when the first secret's provider needs no seed. With no `fnox_secrets` there is nothing to test, and it says "not tested".
- **A rejection is fnox's error code `fnox::provider::auth_failed`, or its `cli_failed` with Bitwarden's answer `"error":"invalid_client"` below it.** A secret whose name holds either word is not one. Anything else is "could not be tested", and never drops or replaces a stored seed: offline, a provider that is down or limits requests (429, 503), or a secret that does not exist. A missing `fnox` is neither: bake reads and writes the store through it, so `setup-fnox` shows that cause and exits 1. Proved on 2026-12-24: the real Bitwarden answers a bad token with `Received error message from server: [400 Bad Request] {"error":"invalid_client"}` and exit 1, and fnox 1.54.0 prints `cli_failed` on its `Error:` line with that text below it. For a failed fnox call, bake never shows fnox's own text, which may quote the config, where a secret may sit in the wrong field, or a provider's answer. It shows fnox's error code and bake's own sentence for the codes in `FNOX_REASONS`. With no code, it says one of these: fnox found no config file, fnox gave no error code, fnox exited without printing an error, or `fnox --version` failed, so bake cannot use fnox here. When fnox printed nothing, bake runs `fnox --version` to tell the last two apart. The message of a failed fetch states facts and does not guess the cause. Its lines come in one order: what failed, with fnox's code; one line for each declared seed (passed from the store, passed from the environment, or not set); what to check, one list for every code (the credential, the network, the fnox config file, a login not listed in `fnox_seed_secrets`, an optional key with no value), left out when `fnox --version` failed and when the provider did not find the secret (`fnox::provider::secret_not_found`), which gets only its own advice here; then the `fnox` command that shows fnox's message in a terminal. The command is alone on the last line: below the error box in `get`, and under "To see why, run:" after the total in `refresh` and after the rows in `setup-fnox`. It ends in `>/dev/null`, so it never prints the value. When `refresh` fails for several keys, each distinct command is on its own line there, once, and the exception's own message still holds them. The key in the command is quoted for the shell when it needs it. A failed `fnox config-files` keeps this order, with no seed lines. The command reads each seed from the store with `bake secret get`, except one that was passed from the environment. When another value is exported for that seed, it runs `bake secret get` under `env -u`, since `get` prints the exported value first.
- **A key's `default` never hides a failed provider.** fnox 1.54.0 then prints the `default`, exits 0 and warns "Falling back to default value for secret" on stderr (seen). bake asks only whether the key has a `default`, never what provider it has. It looks for the key in every file `fnox config-files` lists, in every profile's table. When it cannot tell (a file it cannot read, a form it does not know, the key in no listed file, a profile with `inherits`, whose file fnox does not list), it treats the key as having one. For such a key, bake sets `FNOX_IF_MISSING=error` and takes any stderr output at exit 0 as a failed fetch, in `setup-fnox` and in `get`, whatever its words. An optional key with no value then fails too, with `fnox::config::error`, the list of checks says so, and the command on the last line holds `--if-missing error`, since a plain `fnox get` does not fail there. The message says only that fnox warned, since the warning may be harmless, such as an audit log fnox cannot write (seen). For any other key, bake leaves `if_missing` alone and a warning at exit 0 fails nothing, so an optional key stays optional. Every fetch sets `RUST_LOG=warn`, since `RUST_LOG=error` and `if_missing = "ignore"` each hide the warning (seen). Only a rejection is still read from the warning's words: with other words the seed is "not tested", never "tested". The `default` of a key with no provider is the value: fnox prints it with no warning (seen). fnox's audit log cannot tell a `default` from a fetched value (seen).
- To swap a seed that still works, export the new one, which must pass the test, or run `bake secret set` with the seed's name.
- It exits 0 only when every declared seed is stored, was not rejected, and was read back from the file. The in-memory layer cannot answer that check: it hides a failed save from the same process (seen).
- It stores each tracked entry it can read once more, unchanged, so older entries take the `--env false` flag. There is no other migration. An entry that is no longer tracked keeps no flag until the user deletes it.

**Errors**: the error for any failed fetch says where each declared seed was passed from, also for `fnox::provider::secret_not_found`, since a token without access may get the same code. From the store, it names `bake secret set` with the seed's name. From the environment, it names the variable to update or unset. For a seed that is not set, it names `bake setup-fnox`. When `setup-fnox` refuses a pasted seed, the error says to run it again and gives no `fnox` command, since that command would read the store. A seed that the store holds but cannot give back is reported with the store's cause.

### Docs

- The secrets page shows the data-only form, `set` without a value, `del --all`, the capture form of `get`, how `setup-fnox` tests a seed and the limits of that test, `get_seed_secrets()`, `resolve_secret()`, and the threat model in short, with the empty value an outer program gets when `get` fails. The cache page drops `NullCache`. The spaces page changes where it describes `FnoxSpace` and `setup-fnox`.
- The glossary's "Refreshable cache" entry says values are stored "with a TTL". It becomes "with an optional TTL", since `bake secret` sets none.

## Testing Decisions

- A good test runs the command and checks the exit code, stdout, stderr, and what the store holds afterwards. It does not check which private method ran.
- **Main seam**: the `bake secret` commands and `setup-fnox`, run through the CLI test runner on a small bakebook. The existing tests of `SecretUtils` and `FnoxSpace` already work this way.
- **Second seam**: the one helper that spawns fnox. Tests replace it with a fake that records arguments, stdin and environment, and answers with fnox's real error codes: `fnox::encryption::age::decrypt_failed`, `fnox::encryption::age::identity_read_failed`, `fnox::config::invalid_toml`, `fnox::config::write_failed`, `fnox::secret::not_found`, `fnox::provider::auth_failed`. fnox gives a different code when the provider's CLI fails for another reason, such as the network: take it from the real fnox.
- The cache backends keep their own unit tests, since a work library uses that layer directly.
- Some tests pin behaviour this spec changes, and must be rewritten, not deleted: a chained cache whose backends all fail on `set`, the vault exporting the seed to the environment, a cached seed skipping the prompt, `del` without arguments deleting everything, and a missing age key only printing an error.
- Every ticket ends with a run against the real fnox in a throwaway folder, with a throwaway age key and fake values. fnox's exit codes are the part a fake can get wrong.

## Out of Scope

- Writing to fnox in parallel.
- `a-b` and `a_b` sharing one slot in the store.
- Automatic expiry of cached secrets.
- The default keyring namespace that bakebooks share. A bakebook that needs its own overrides `get_secret_namespace()`.
- Moving to fnox's own cache or sync. ADR 0003 stays as written.
- Masking or guarding what `fnox` prints when it is called directly.
- `bakefile env` and `bakefile export`: their `--secret`/`-s` flag stays as it is.

## Further Notes

**Order of the tickets.** The class change goes first. Every fix touches the classes it reshapes, and a fix written first would be written against hooks that then go away. The store comes second, because both later tickets need it to raise. The last two do not depend on each other and can run in parallel. Both edit these files, so the second to merge resolves them:

- `src/bakelib/refreshable_cache/fnox.py`: 03 changes only how the fetch function strips the value, 04 the rest.
- `src/bakelib/bakebooks/secret/secret.py`: 03 owns it. 04 touches it only to call 03's mask helper on seeds, when 04 merges second.
- `src/bakelib/spaces/misc/fnox.py`: 04 owns it. 03 touches it only for that same call, when 03 merges second.
- `docs/site/bakelib/secrets.mdx`, and `tests/unit/bakelib/refreshable_cache/test_fnox_fetch_fn.py`.

**The maintainer's choices**, settled on the prototype: `list` prints one line per secret, and `setup-fnox` tests the stored seed instead of taking a `--replace` flag.

**`get` always prints**, decided by the maintainer on 2026-12-23. `bake secret get KEY` prints the value for everyone, as `op read` does. This replaces the agent guard an earlier version of this spec had, with its agent detection. Turned down:

- `--reveal` for agents only: it needs agent detection, and an agent can add the flag.
- `--reveal` for everyone: an agent can add it just the same, and every script that captures `get` would need it.
- `bake secret reveal`: a second command for what `get` does.
- `bake secret run`: the capture form already passes a value to one program.

**Profiles need no lookup in bake**, found in ticket 02: an earlier version of this spec had bake look in the profile's table itself before it called `fnox get`. `fnox get --no-defaults` answers from the active profile's table only, tested with the real fnox 1.54.0 in `tests/integration/fixtures/bakelib/test_fnox_secrets.py`.

**Store calls and the user's fnox settings**: bake runs fnox on the store without `FNOX_AGE_KEY`, which fnox prefers to the store's own key file, and with `FNOX_CONFIG_DIR` set to a path that holds no config, since fnox adds its global config to every `-c` file. A fetch keeps both.

**The store's age key file**: a store keeps the key file it was made with. When `fnox_age_key_file` names another one, a read or a write raises an error with both paths. An age key file with more than one identity is refused before the store is made.

**Writes to the fnox store**: `set`, `refresh` and `del` hold one lock per store file, so two bake processes never lose a write that reported success. The lock does not use `machine_lock()`, which writes the command line, and so the value, to a file. The copy is named `new-<file name>.local.toml`, which the `*.local.toml` line in `.gitignore` covers and fnox accepts. A link to a file on another filesystem is refused, since the file cannot be replaced in one step there. A store or `.gitignore` in the project that links out of it is refused too, with an error that names the link. A link that stays inside keeps working, and so does a store that `BAKE_FNOX_CACHE_FILE` or `cache_file` puts elsewhere.

**The store's file name**: bake refuses a store named `fnox.<name>.toml` or `.fnox.<name>.toml`, except `fnox.local.toml` and `.fnox.local.toml`. fnox 1.54.0 takes such a file for a profile's config and finds no secret in it (seen).

**Known limits of the fnox store**, not fixed:

- The copy bake writes to during a save can be swapped after the check and before fnox opens it. On Windows the same holds for the file a read opens.
- An untracked store with an entry that someone else encrypted to the user's own public key is accepted. A public key is enough to encrypt.
- When `git ls-files` fails, or git is not installed, bake takes the file as untracked, and only the check of its content guards.
- A `fnox set` or `fnox remove` run by hand on the store ignores the lock. Run while bake saves, it can lose its own change or bake's.
- The lock file lives in the user's cache folder. Two processes with a different `HOME` or `XDG_CACHE_HOME` do not share it.
- A store file that is itself a mount point, such as one file mounted into a container, cannot be replaced, so a save there is refused.
- A bake killed during a save leaves the copy behind. It holds encrypted values only, and the next save replaces it.
- A store under a custom name (`BAKE_FNOX_CACHE_FILE` or `cache_file`) is not matched by the `*.local.toml` line bake adds to `.gitignore`. Its values are encrypted.
- Switching `FNOX_PROFILE` inside one process is not supported: the in-memory layer does not tell profiles apart.

**Judgement calls**, made here because the approved decisions leave them open:

1. A `get` that fetched a value but could not save it warns and exits 0. Failing would break CI runners that have no store.
2. The mask goes to stderr. On stdout it would break the exact value.
3. `list` exits 1 when the store cannot be read.
4. `setup-fnox` exits 1 with no terminal and no exported seed. Today it says "Skipped" and exits 0.
5. An exported seed is stored without asking, but not when the provider rejects it: a stale variable would otherwise overwrite a working seed.
6. A seed that could not be tested is still saved when the store holds no other, with a warning and exit 0, so that `setup-fnox` works offline.
7. `list` shows a stored seed as `saved on this machine, set by you`, also after a rejection. It said `stored, not tested` until a new-user review saw that right after `setup-fnox` had said `tested, stored`. A record of them would be state that goes stale when the token changes.
8. `refresh` on a seed has nothing to fetch, and names `bake setup-fnox`. Today it prompts, and would store a seed nobody tested.
9. `get_seed_secrets()` and `resolve_secret()` are public, so that `list-bws` and readiness checks have one supported way.
10. A replaced age key gives an error with instructions. bake deletes nothing itself.
11. `catch_refresh` stays although only `acatch_refresh` is used in the surveyed repos. It is the documented sync form of the same feature, and the cache page is built around it.

**To confirm while building.**

- That the GitHub Actions runner honours `::add-mask::` on stderr, and decodes `%25` there (ticket 03, on a real runner). If it does not honour stderr, stop and ask: the mask and the exact value then conflict.
- Confirmed on 2026-12-24 (ticket 04): fnox 1.54.0 reports a refused connection, a 429 and a 503 as `cli_failed`, not `auth_failed`, with a fake `bws` that prints those errors. It also reports the real answer to a bad token (400 `invalid_client`) as `cli_failed`, so bake looks for `invalid_client` in the text too. fnox decides by words in the error of Bitwarden's CLI.
