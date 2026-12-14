# PoC: stepped `test` (throwaway)

Answers which CLI shape `test` takes and whether a step needs several tiers. Fake steps (`fake.sh`, `fake-build.sh`, `needs-build.sh`) stand in for cargo, pytest and `maturin develop`; `needs-build.sh` fails when the build step did not run.

- `bakefile.py` monkeypatches bake so `Step(tier=...)` takes a tuple, and uses `interactive=True` as a stand-in for `fold=False`.
- `test-integration`, `test-e2e` and `test-all` are hand-written aliases over `test`.

Run it one command at a time from this folder, with `alias bake=<repo>/.venv/bin/bake`:

```bash
rm -f .built
bake test --plan
bake test
bake test -s
bake test -a
bake test --tier integration --plan
bake test --tier integration
bake test --tier integration --exclude maturin-develop   # the failure multi-tier prevents
bake test-integration --plan
bake --help
```

`try.sh` runs them all at once.
