# Secrets

`bake secret` stores a project's secrets on the user's machine, in the system keyring (`SecretUtils`) or age-encrypted in `fnox.local.toml` (`FnoxSpace`), and `bake setup-fnox` tests and stores the seed secret. The contract is `docs/site/bakelib/secrets.mdx`.

## Sub-features

- `secret-keyring` drives `set` (prompt and pipe), `get`, `list`, `refresh`, `del`, `del --all` and the dry run with `SecretUtils`.
- `secret-cache-mode` drives the same commands with `BAKE_SECRET_CACHE_MODE` set to `memory` and to an invalid value.
- `secret-fnox` drives the same commands with `FnoxSpace`, the real `fnox` and a fake `bws`.
- `secret-setup-fnox` drives `bake setup-fnox` with a missing, good, rejected, untestable and exported seed secret.
- `secret-fnox-memory` drives `bake setup-fnox` and `get` with `BAKE_SECRET_CACHE_MODE=memory` and an exported, missing, rejected and untestable seed secret.
- `secret-errors` reads each error as a user: it says what went wrong and what to do next.
- `secret-attacks` runs bake in projects with planted files: it runs nothing from them, uses no planted key and writes nothing outside the project.
- `secret-no-leak` looks for a value in the command lines, output, debug log, files and git.

## How to get to it (user POV)

- `class MyBakebook(SecretUtils)` or `class MyBakebook(FnoxSpace)` in `bakefile.py`, then `bake secret <command>` and `bake setup-fnox`.

## Driving it with the sandbox shell

Preconditions:

- `scripts/prepare "$RUN"` ran, with `--no-clone` when this is the only feature. Then, from the checkout, `.agents/skills/verify-bakefile/scripts/prepare-secrets "$RUN"` builds `$RUN/secrets` in seconds. Run it again to start over.
- **Guard.** Start every shell with `RUN=<run folder>; . "$RUN/secrets/env.sh" && cd "$RUN/secrets/keyring" || exit 1` (or `.../fnox`), and run no `bake secret`, `bake setup-fnox` or `fnox` without it. It gives a scratch `HOME` and `XDG_*`, unsets the caller's credential variables, puts the fake `bws` first on `PATH`, replaces the macOS keychain with a file, and sends network calls to a dead proxy.
- **Doctor.** `command -v bake fnox age-keygen bws` prints `bake` under `$RUN/built/built/bin/` and the others under `$RUN/secrets/bin/`; `bake --version` prints `0.0.0+checkout`; `fnox config-files`, from `fnox/`, lists only files in `$RUN/secrets/fnox/`; `python -c "import keyring; print(keyring.get_keyring())"` with `$RUN/secrets/.venv/bin/python` names `canary_keyring.FileKeyring`. Stop on anything else.
- Every fake value starts with a marker, the canary. Write one only as its variable (`$TYPED`, `$TOKEN`, `$NEW_TOKEN`, `$BAD_TOKEN`): a literal one puts your own shell in the process list and shows as a leak.

`try <exit code> <command>` prints the output and `ok` or `BAD`, and `ANSWER=<text> try ...` types the text at each prompt on a terminal. `WANT=<text> try ...` is also `BAD` when the output does not hold the text. `same <label> <got> <wanted>` compares without printing. Both write to `$RUN/evidence/secrets.log`. `leaks` lists each place that holds a canary.

- **Control.** The leak check must be able to fail. This prints two places and `leaks: 2`:

    ```sh
    printf %s "$TYPED" >"$RUN/secrets/tmp/control"
    sh -c 'watch-argv control; :' sh "$TYPED"
    leaks
    rm "$RUN/secrets/tmp/control" "$RUN/secrets/log/ps-leaks.log"
    ```

- **Keyring**, in `keyring/`:

    ```sh
    for args in "set TYPED_KEY" "get API_KEY" "refresh API_KEY" "del --all"; do try 0 sh -c "bake -n secret $args"; done
    try 0 bake secret list
    try 1 bake secret get TYPED_KEY
    try 1 bake secret get NOPE
    ANSWER=$TYPED try 0 bake secret set TYPED_KEY
    same prompt "$(bake secret get TYPED_KEY)" "$TYPED"
    ANSWER="$TYPED"$'\n'"$BAD_TOKEN" try 1 bake secret set TYPED_KEY
    try 2 bake secret set TYPED_KEY "$BAD_TOKEN"
    printf '' | try 1 bake secret set TYPED_KEY
    printf '  \n' | try 1 bake secret set TYPED_KEY
    same refused-saves-nothing "$(bake secret get TYPED_KEY)" "$TYPED"
    printf '%s\n b \n\n' "$TYPED" | try 0 bake secret set TYPED_KEY
    same pipe "$(bake secret get TYPED_KEY; echo .)" "$(printf '%s\n b \n\n.' "$TYPED")"
    try 0 bake use
    same fetched "$(bake secret get API_KEY)" "$(cat "$RUN/secrets/stand-in/API_KEY")"
    printf %s "$NEW_TOKEN" >"$RUN/secrets/stand-in/API_KEY"
    try 0 bake secret refresh
    same refreshed "$(bake secret get API_KEY)" "$NEW_TOKEN"
    try 1 bake secret refresh TYPED_KEY
    bake -vvv secret get API_KEY 2>"$RUN/secrets/tmp/debug-keyring.log" >"$RUN/secrets/stand-in/out"
    try 0 bake secret list
    try 2 bake secret del
    try 0 bake secret del TYPED_KEY
    try 0 bake secret del --all
    try 0 bake secret list
    ```

    `list` shows one line per secret: first `not saved yet, bake fetches it on first use` for `API_KEY` and ``not saved, run `bake secret set TYPED_KEY` `` for `TYPED_KEY`, so the dry runs saved nothing, then `saved on this machine` and `saved on this machine, set by you`, then the first state again. `refresh` with no key ends with a total, shows `TYPED_KEY`, which has nothing to fetch, as `kept, nothing fetched`, and still exits `0`. `refresh TYPED_KEY` shows it as `not refreshed`.

- **Cache mode**, in `keyring/`, after the step above:

    ```sh
    printf %s "$TYPED" | try 0 bake secret set TYPED_KEY
    export BAKE_SECRET_CACHE_MODE=memory
    printf %s "$NEW_TOKEN" | WANT="BAKE_SECRET_CACHE_MODE is" try 1 bake secret set TYPED_KEY
    WANT="BAKE_SECRET_CACHE_MODE is" try 1 bake secret del TYPED_KEY
    WANT="BAKE_SECRET_CACHE_MODE is" try 1 bake secret del --all
    WANT="fetched, not saved" try 0 bake secret refresh API_KEY
    WANT="fetched and not saved" try 0 bake secret refresh
    WANT="BAKE_SECRET_CACHE_MODE is" try 0 bake secret list
    same memory-fetches "$(bake secret get API_KEY)" "$(cat "$RUN/secrets/stand-in/API_KEY")"
    try 1 bake secret get TYPED_KEY
    for mode in "" MEMORY; do
        for args in list "get API_KEY" "del --all" refresh; do
            BAKE_SECRET_CACHE_MODE=$mode WANT="Environment variable: BAKE_SECRET_CACHE_MODE" try 1 sh -c "bake secret $args"
        done
    done
    unset BAKE_SECRET_CACHE_MODE
    same memory-keeps-the-store "$(bake secret get TYPED_KEY)" "$TYPED"
    WANT="Values are kept in the system keyring" try 0 bake secret list
    try 0 bake secret del --all
    ```

    In `memory`, `list` shows `API_KEY` as `not saved, bake fetches it on each run that needs it` and `TYPED_KEY` as `not set`, although the store holds a value for `TYPED_KEY`.

- **Set up fnox**, in `fnox/`:

    ```sh
    WANT="fnox not found" try 1 env PATH="$RUN/built/built/bin:/usr/bin:/bin" bake -n setup-fnox # ends as the real run does
    try 0 bake -n setup-fnox
    ls "$HOME/.config" # empty: the dry run made no age key
    try 1 bake secret get API_KEY
    try 1 bake setup-fnox
    FNOX_BWS_ACCESS_TOKEN="  " WANT="FNOX_BWS_ACCESS_TOKEN  not set" try 1 bake setup-fnox
    ANSWER=$BAD_TOKEN try 1 bake setup-fnox
    try 0 bake secret list
    ANSWER=$TOKEN try 0 bake setup-fnox
    try 0 bake setup-fnox
    printf %s "$NEW_TOKEN" >"$RUN/secrets/stand-in/token" # the stored one is now rejected
    try 1 bake setup-fnox
    ANSWER="  " try 1 bake setup-fnox
    ANSWER=$BAD_TOKEN try 1 bake setup-fnox
    same rejected-keeps-old "$(bake secret get FNOX_BWS_ACCESS_TOKEN)" "$TOKEN"
    WANT="fnox warned, so bake cannot tell the value" try 1 bake secret get DEFAULTED_KEY
    ANSWER=$NEW_TOKEN try 0 bake setup-fnox
    same replaced "$(bake secret get FNOX_BWS_ACCESS_TOKEN)" "$NEW_TOKEN"
    touch "$RUN/secrets/stand-in/offline"
    try 0 bake setup-fnox
    FNOX_BWS_ACCESS_TOKEN=$TOKEN try 0 bake setup-fnox
    same untested-keeps-old "$(bake secret get FNOX_BWS_ACCESS_TOKEN)" "$NEW_TOKEN"
    WANT="fnox warned, so bake cannot tell the value" try 1 bake secret get DEFAULTED_KEY
    rm "$RUN/secrets/stand-in/offline"
    FNOX_BWS_ACCESS_TOKEN=$BAD_TOKEN try 1 bake setup-fnox
    same exported-bad-keeps-old "$(bake secret get FNOX_BWS_ACCESS_TOKEN)" "$NEW_TOKEN"
    ```

    The good seed reads `tested, saved`, then `tested, kept` with no prompt. Offline reads `kept, not tested`, and for the exported one `kept the saved one`. Neither `get DEFAULTED_KEY` prints `the-fallback`: fnox exits `0` with the default and a warning, so bake refuses the value.

- **fnox in memory mode**, in `fnox/`, after the step above, whose store still holds `$NEW_TOKEN`:

    ```sh
    before=$(cksum fnox.local.toml)
    export BAKE_SECRET_CACHE_MODE=memory
    WANT="Export FNOX_BWS_ACCESS_TOKEN" try 1 bake setup-fnox
    WANT="Export FNOX_BWS_ACCESS_TOKEN" try 1 bake secret get FNOX_BWS_ACCESS_TOKEN
    WANT="FNOX_BWS_ACCESS_TOKEN is not set" try 1 bake secret get API_KEY
    WANT="export FNOX_BWS_ACCESS_TOKEN" try 0 bake secret list
    FNOX_BWS_ACCESS_TOKEN=$NEW_TOKEN WANT="would test it from the environment" try 0 bake -n setup-fnox
    FNOX_BWS_ACCESS_TOKEN=$NEW_TOKEN WANT="FNOX_BWS_ACCESS_TOKEN  tested" try 0 bake setup-fnox
    BWS_ACCESS_TOKEN=$NEW_TOKEN WANT="FNOX_BWS_ACCESS_TOKEN  tested" try 0 bake setup-fnox
    FNOX_BWS_ACCESS_TOKEN=$BAD_TOKEN WANT="rejected" try 1 bake setup-fnox
    same memory-fetches "$(FNOX_BWS_ACCESS_TOKEN=$NEW_TOKEN bake secret get API_KEY)" "$(cat "$RUN/secrets/stand-in/API_KEY")"
    touch "$RUN/secrets/stand-in/offline"
    FNOX_BWS_ACCESS_TOKEN=$NEW_TOKEN WANT="FNOX_BWS_ACCESS_TOKEN  not tested" try 0 bake setup-fnox
    rm "$RUN/secrets/stand-in/offline"
    unset BAKE_SECRET_CACHE_MODE
    same memory-saves-nothing "$(cksum fnox.local.toml)" "$before"
    same memory-keeps-the-seed "$(bake secret get FNOX_BWS_ACCESS_TOKEN)" "$NEW_TOKEN"
    ```

    No command asks for a value. No error names `bake setup-fnox` or says that a seed secret was or was not saved: a missing one is to be exported.

- **fnox store**, in `fnox/`, after the step above:

    ```sh
    same fetched "$(bake secret get API_KEY)" "$(cat "$RUN/secrets/stand-in/API_KEY")"
    ANSWER=$TYPED try 0 bake secret set API_KEY
    same local "$(bake secret get API_KEY)" "$TYPED"
    try 0 bake -n secret del --all
    try 0 bake secret list
    try 0 bake secret refresh
    same refreshed "$(bake secret get API_KEY)" "$(cat "$RUN/secrets/stand-in/API_KEY")"
    try 2 bake secret set API_KEY "$TYPED"
    before=$(cksum fnox.local.toml)
    chmod 500 . # a folder bake cannot write in: a dry run fails as the real run does
    for args in "set API_KEY" "del API_KEY" "del --all" "refresh API_KEY"; do
        printf %s "$TYPED" | WANT="bake cannot write in the folder" try 1 sh -c "bake -n secret $args"
        printf %s "$TYPED" | try 1 sh -c "bake secret $args"
    done
    chmod 700 .
    same read-only-keeps-the-store "$(cksum fnox.local.toml)" "$before"
    bake -vvv secret get API_KEY 2>"$RUN/secrets/tmp/debug-fnox.log" >"$RUN/secrets/stand-in/out"
    git add -A && git commit -qm all && git ls-files
    leaks
    try 0 bake secret del API_KEY
    try 0 bake secret del --all
    try 0 bake secret list
    ```

    `git ls-files` lists no `fnox.local.toml`. `leaks` runs while the store is full and prints `leaks: 0`.

- **Several keys at once**, in `fnox/`, after the step above. `MISSING_KEY` is one that fnox does not know, and the `bws` in `tmp/slow` answers too late:

    ```sh
    ANSWER=$NEW_TOKEN try 0 bake setup-fnox
    cp bakefile.py "$RUN/secrets/tmp/bakefile.py"
    sed 's/"DEFAULTED_KEY")/"DEFAULTED_KEY", "MISSING_KEY")/' "$RUN/secrets/tmp/bakefile.py" >bakefile.py
    try 1 bake secret refresh
    cp "$RUN/secrets/tmp/bakefile.py" bakefile.py
    mkdir -p "$RUN/secrets/tmp/slow"
    printf '#!/bin/sh\nexec sleep 30\n' >"$RUN/secrets/tmp/slow/bws"
    chmod +x "$RUN/secrets/tmp/slow/bws"
    before=$(cksum fnox.local.toml)
    PATH="$RUN/secrets/tmp/slow:$PATH" bake secret refresh # on a terminal: press Ctrl-C while the rows spin
    echo $?
    same interrupted-saves-nothing "$(cksum fnox.local.toml)" "$before"
    ```

    The first `refresh` shows `MISSING_KEY` as `failed` and `API_KEY` and `DEFAULTED_KEY` as `refreshed`. On a terminal, a key whose fetch has ended says `fetched` until the saves; in a pipe, the `●` rows of all three print before the first result row. In the second, `API_KEY` and `DEFAULTED_KEY` show a spinner and a clock at once, then both say `interrupted`, the seed secret `FNOX_BWS_ACCESS_TOKEN` says `kept, nothing fetched`, the total ends in `nothing saved`, and `echo` prints `130`.

- **Empty value and no value**, in `fnox/`, after the step above, which left a saved copy of `API_KEY`:

    ```sh
    cp "$RUN/secrets/stand-in/API_KEY" "$RUN/secrets/stand-in/full"
    cp fnox.toml "$RUN/secrets/tmp/fnox.toml"
    before=$(cksum fnox.local.toml)
    : >"$RUN/secrets/stand-in/API_KEY"
    WANT="Secret 'API_KEY' is empty in the remote" try 1 bake secret refresh API_KEY
    WANT="The saved copy stays in use" try 1 bake secret refresh API_KEY
    sed 's/^API_KEY = .*/API_KEY = { if_missing = "ignore" }/' "$RUN/secrets/tmp/fnox.toml" >fnox.toml
    WANT="fnox has no value for 'API_KEY'" try 1 bake secret refresh API_KEY
    same empty-keeps-the-copy "$(cksum fnox.local.toml)" "$before"
    try 0 bake secret del API_KEY
    WANT="fnox has no value for 'API_KEY'" try 1 bake secret get API_KEY
    cp "$RUN/secrets/tmp/fnox.toml" fnox.toml
    WANT="Secret 'API_KEY' is empty in the remote" try 1 bake secret get API_KEY
    mv "$RUN/secrets/stand-in/full" "$RUN/secrets/stand-in/API_KEY"
    ```

    Each error names the cause and what to change. Neither one replaces or drops the saved copy.

- **Failed refresh and expired copy**, in `fnox/`, after the step above. The remote gets a new value first, so an old value can only be the saved copy:

    ```sh
    try 0 bake secret refresh API_KEY
    old=$(cat "$RUN/secrets/stand-in/API_KEY")
    printf %s "$TYPED" >"$RUN/secrets/stand-in/API_KEY"
    touch "$RUN/secrets/stand-in/offline"
    WANT="Any saved copy is unchanged." try 1 bake secret refresh API_KEY
    same failed-refresh-keeps-the-copy "$(bake secret get API_KEY)" "$old"
    cp bakefile.py "$RUN/secrets/tmp/bakefile.py"
    lifetime() { printf 'from bakelib.refreshable_cache import registry\n\nregistry.RefreshableCacheRegistry.ttl = %s\n' "$1" | cat - "$RUN/secrets/tmp/bakefile.py" >bakefile.py; }
    lifetime 3600
    WANT="Any saved copy is unchanged." try 1 bake secret refresh API_KEY
    lifetime 0 # every copy has expired, the seed secret's too, so export that one
    export FNOX_BWS_ACCESS_TOKEN=$NEW_TOKEN
    WANT="the provider's command failed" try 1 bake secret refresh API_KEY
    same expired-is-not-kept "$(bake secret refresh API_KEY 2>&1 | grep -cE 'stays in use|kept')" 0
    WANT="the provider's command failed" try 1 bake secret get API_KEY
    rm "$RUN/secrets/stand-in/offline"
    : >"$RUN/secrets/stand-in/API_KEY"
    WANT="is empty in the remote" try 1 bake secret refresh API_KEY
    WANT="The saved copy of 'API_KEY' has expired and is no longer used" try 1 bake secret refresh API_KEY
    same expired-and-empty-is-not-kept "$(bake secret refresh API_KEY 2>&1 | grep -cE 'stays in use|kept')" 0
    unset FNOX_BWS_ACCESS_TOKEN
    cp "$RUN/secrets/tmp/bakefile.py" bakefile.py
    printf %s "$old" >"$RUN/secrets/stand-in/API_KEY"
    ```

    With an expired copy, a failed fetch still says `Any saved copy is unchanged.`, and `get` does not fall back to the copy.

- **Attacks**, in `attacks/`, one planted project per folder. The two `live` lines are the control: without bake, both planted commands run.

    ```sh
    cd "$RUN/secrets/attacks" || exit 1
    (cd exec && fnox get bakebook__API_KEY) >/dev/null 2>&1; same exec-is-live "$(ls ran)" exec; rm -f ran/exec
    git -C bare/app ls-files; same bare-is-live "$(ls ran)" bare; rm -f ran/bare
    (cd link-store && try 0 bake setup-fnox) # makes the age key when no earlier step did
    own=$(age-keygen -y "$HOME/.config/fnox/age.txt") planted=$(age-keygen -y planted-age.txt)
    printf '[providers.bake-cache-age]\ntype = "age"\nkey_file = "%s"\nrecipients = ["%s", "%s"]\n' "$HOME/.config/fnox/age.txt" "$planted" "$own" >recipient/fnox.local.toml

    before=$(files .)
    foreign="bake did not write it like this" link="a link that leaves the project" broken="it is not valid TOML"
    for project in exec recipient; do # a store bake did not write
        (cd $project && WANT=$foreign try 1 bake secret get API_KEY; printf %s "$TYPED" | WANT=$foreign try 1 bake secret set API_KEY)
    done
    for project in link-store link-gitignore; do # a link out of the project
        (cd $project && printf %s "$TYPED" | WANT=$link try 1 bake secret set API_KEY)
    done
    cd broken # a dry run on a broken store ends as the real run does, but for the time on the total
    no_times() { sed -E 's/  ([0-9]+m[0-9]{2}|[0-9]+\.[0-9])s$//'; }
    for args in "set API_KEY" "del API_KEY" "del --all" "refresh API_KEY" "refresh"; do
        printf %s "$TYPED" | WANT=$broken try 1 sh -c "bake -n secret $args"
        same "dry $args" "$(printf %s "$TYPED" | sh -c "bake -n secret $args" 2>&1 | no_times)" "$(printf %s "$TYPED" | sh -c "bake secret $args" 2>&1 | no_times)"
    done
    cd ..
    same refused-changes-nothing "$(files .)" "$before"

    cd bare/app # a folder that passes for a bare git repo
    printf %s "$TYPED" | try 0 bake secret set API_KEY
    same bare-works "$(bake secret get API_KEY)" "$TYPED"
    cd ../../dotenv # a .env that names a planted age key
    printf %s "$TYPED" | try 0 bake secret set API_KEY
    same env-key-unused "$(grep -c "$planted" fnox.local.toml)" 0
    same own-key-used "$(grep -c "$own" fnox.local.toml)" 1
    cd ..
    same nothing-ran "$(ls ran)" ""
    ```

    A refusal with another sentence than `WANT` names is a `BAD`: bake stopped before it reached the plant, so the check proved nothing.

- **Verdict.** `leaks` prints `leaks: 0` again, `sort "$RUN/secrets/log/argv.log" | uniq -c` shows `keyring`, `fnox ... set`, `age-keygen` and `bws` calls, so the command lines were watched, and `grep -c BAD "$RUN/evidence/secrets.log"` prints `0`. Then read the log once as a user: each error says what failed and what to do or check next. A failed fetch in `get` also says where each seed secret was passed from, or that it is not set, and lists what to check, the fnox config file included. Its last line, below the error box, is a `fnox` command that ends in `>/dev/null`. `refresh` prints that command after the total and `setup-fnox` after the rows, both under `To see why, run:`.

## Gotchas

- The leak check sees the command lines alive when `fnox`, `age-keygen`, `bws` or the keyring starts, bake's own included. It does not sample between those moments.
- `stand-in/` holds the canaries by design: the fake Bitwarden, the file behind the fake keyring, and what `get` printed. A real keyring is never driven, so its own dialogs are not covered.
- `fnox` and `age-keygen` come from the checkout's mise tools (`mise which`). `prepare-secrets` stops when one is not installed.
- Not driven here, since `tests/integration/fixtures/bakelib/test_fnox_secrets.py` covers them: GitHub Actions masks, fnox profiles, a lost or replaced age key, a damaged entry in a store and two writers at once.
