# A memory-only mode for cached secrets

Status: needs-triage

2026-12-23, agreed with the maintainer: build it after the release that carries the `bake secret` rework. The default keeps today's behaviour, so adding it later breaks nothing.

The same code runs on a laptop and on a remote machine (a server, a CI runner, a VM). The laptop keeps fetched secrets on disk; the remote machine often must not. The code should not need an `if` for that.

2026-12-23, the maintainer: CI always uses `memory`, so it needs no clean-up step, and the docs describe none.

## Agreed shape

| Where             | Name                     | Values                                                  |
| ----------------- | ------------------------ | ------------------------------------------------------- |
| Environment       | `BAKE_SECRET_CACHE_MODE` | `persistent` or `memory`                                |
| Bakebook field    | `bake_secret_cache_mode` | `Literal["persistent", "memory"]`, default `persistent` |
| Registry argument | `cache_mode`             | the same, default `persistent`                          |

- `backends` says which stores the app may use; `cache_mode` says whether this machine may save anything. In `memory`, `RefreshableCacheRegistry` leaves out its persistent backends. A backend says whether it is persistent, and a custom one counts as persistent unless it says otherwise.
- `vault()` in `SecretUtils` and `FnoxSpace` passes the field straight through.
- The registry never reads the environment. An app without a bakebook adds the field to its own settings and passes it in.
- No automatic detection of a remote machine: a plain VM looks like a laptop, and tools set `CI` on laptops. No delete at exit: a killed process skips it.

## Proposed behaviour in `memory`, to settle in the spec

- `set` and `del` exit 1, name the variable, and leave any file untouched.
- `refresh` fetches and says the value was not stored, exit 0.
- `list` says where values are kept, in both modes, and never reads the file in `memory`. The worst failure is believing the mode is on when it is not, for example after misspelling the variable.
- `setup-fnox` and the setup-dev steps create no age key and never prompt; seeds come from the environment only.
- Typed keys with no source read as not set.
- An invalid or empty value fails every command and never falls back to disk. Prove it with a test: it was read from the pydantic settings, not run.
- The commands that reach the store's file outside the registry must check the field themselves.
