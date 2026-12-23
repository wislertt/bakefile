# 01: Declare secrets as data, and raise bakelib's own errors

**What to build:** A bakebook lists its fnox secrets and its seed secrets as two class attributes and writes nothing else. The type parameter, the unused hooks, wrappers and names listed in the spec's "Classes" section are gone. Library code raises bakelib's own errors, which bake shows as one error with no traceback. Apart from the error handling below, what the commands do does not change in this ticket.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] A bakebook with only `fnox_secrets` and `fnox_seed_secrets` can `list` and `get` its secrets.
- [ ] That bakebook, and one that returns its own fetch functions from `get_secret_fetch_fns()`, pass the type checker with no cast or type parameter.
- [ ] A space that combines `FnoxSpace` with `DvcSpace` tracks the secrets of both, and one with only the keyring backend works as before.
- [ ] Every name the spec's "Classes" section removes is gone from code, exports, docs and tests, and every name it keeps still works.
- [ ] A class that still sets `_cache_registry_cls`, annotated or not, raises a `BakebookError` when it is defined. The error names both replacements from the spec.
- [ ] The workaround in the base Space for the old `SecretUtils.__init__` is gone, and the vault is still built once per bakebook.
- [ ] A failed fnox fetch and a missing or unusable age key raise bakelib's own errors. No library code in the secrets path raises `typer.Exit` or prints an error.
- [ ] `SecretError` is a `ClickException`, taken from `bake._typer_compat`, and the other errors of the secrets path derive from it as the spec says. A `bake secret` command and a user's own command that calls `get_secret()` both show one error and exit 1, with no traceback.
- [ ] Brackets in an error message are shown as they are, not read as rich markup.
- [ ] `_assert_age_key` raises when the key is missing, and `check-setup-dev` then exits 1.
- [ ] `DvcSpace._remote_env` returns None when a fetch fails, and `dvc check` goes on local-only with its note. `dvc ping` shows the error and exits 1.
- [ ] Tests added: the data-only bakebook, a subclass replacing its parent's `fnox_secrets`, the `FnoxSpace` and `DvcSpace` combination, the removed attribute, each error type raised by the library, each one shown by a command and by a user's own command, and the soft and hard DVC checks with a failed fetch.
- [ ] The secrets page shows the data-only form, the cache page no longer lists `NullCache`, and the glossary says "with an optional TTL".
