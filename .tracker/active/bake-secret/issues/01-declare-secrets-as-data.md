# 01: Declare secrets as data, and raise bakelib's own errors

**What to build:** A bakebook lists its fnox secrets and its seed secrets as two class attributes and writes nothing else. The type parameter, the unused hooks, wrappers and names listed in the spec's "Classes" section are gone. Library code raises bakelib's own errors, which bake shows as one error with no traceback. Apart from the error handling below, what the commands do does not change in this ticket.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] A bakebook with only `fnox_secrets` and `fnox_seed_secrets` can `list` and `get` its secrets.
- [x] That bakebook, and one that returns its own fetch functions from `get_secret_fetch_fns()`, pass the type checker with no cast or type parameter.
- [x] A space that combines `FnoxSpace` with `DvcSpace` tracks the secrets of both, and one with only the keyring backend works as before.
- [x] Every name the spec's "Classes" section removes is gone from code, exports, docs and tests, and every name it keeps still works.
- [x] A class that still sets `_cache_registry_cls`, annotated or not, raises a `BakebookError` when it is defined. The error names both replacements from the spec.
- [x] The workaround in the base Space for the old `SecretUtils.__init__` is gone, and the vault is still built once per bakebook.
- [x] A failed fnox fetch and a missing or unusable age key raise bakelib's own errors. No library code in the secrets path raises `typer.Exit` or prints an error.
- [x] `SecretError` is a `ClickException`, taken from `bake._typer_compat`, and the other errors of the secrets path derive from it as the spec says. A `bake secret` command and a user's own command that calls `get_secret()` both show one error and exit 1, with no traceback.
- [x] Brackets in an error message are shown as they are, not read as rich markup.
- [x] `_assert_age_key` raises when the key is missing, and `check-setup-dev` then exits 1.
- [x] `DvcSpace._remote_env` returns None when a fetch fails, and `dvc check` goes on local-only with its note. `dvc ping` shows the error and exits 1.
- [x] Tests added: the data-only bakebook, a subclass replacing its parent's `fnox_secrets`, the `FnoxSpace` and `DvcSpace` combination, the removed attribute, each error type raised by the library, each one shown by a command and by a user's own command, and the soft and hard DVC checks with a failed fetch.
- [x] The secrets page shows the data-only form, the cache page no longer lists `NullCache`, and the glossary says "with an optional TTL".

## Comments

- 2026-12-23, part B, first run: the data-only form, the type parameter, the removed hooks and wrappers, and the `_cache_registry_cls` error are in.
- The base Space's `__init__` guarded against more than `SecretUtils`: pydantic drops a Space's `model_post_init` when any other `Bakebook` subclass comes first in the bases. The check now runs from `_run_init_steps`, which holds in every base order and when `get_init_steps()` or `model_post_init` is overridden without `super()`. `DvcSpace` checks its remote attributes the same way.
- 2026-12-23, part C: `NullCache`, `upsert_cache` and the two registry subclasses are gone from code, exports and tests. The secrets, cache and spaces pages and the glossary match. No feature page of `verify-bakefile` covers secrets, so none changed.
- 2026-12-23, follow-up: Ctrl+C at a secret prompt stops `dvc check`; it used to go on local-only. An integration test runs the data-only form on the real fnox: `get` prints the value of the profile `FNOX_PROFILE` names, and neither `-vv` nor `-vvv` logs it.
