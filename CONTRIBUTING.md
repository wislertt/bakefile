# Contributing

## Workflow

- Coding standards, including test conventions: [CODING_STANDARDS.md](./CODING_STANDARDS.md).
- Architecture and load flow: [docs/reference/architecture.md](./docs/reference/architecture.md).
- Vocabulary: [docs/reference/GLOSSARY.md](./docs/reference/GLOSSARY.md) and the [Shared glossary](./docs/reference/SHARED-GLOSSARY.md), both listed in [GLOSSARY-MAP.md](./GLOSSARY-MAP.md). Decisions and their reasons: [docs/adr/](./docs/adr/).
- Run `bake lint` and `bake test` before committing. `bake lint --all-tiers` (`-a`) runs every tier, as CI does, and so adds the locked-pins guard. `bake test-integration` runs the slow tests, and `bake test-e2e` the end-to-end tests (see [tests/README.md](./tests/README.md)). Targeted runs: `uv run pytest <path>::<test> -v`.
- Before writing tests, read [tests/README.md](./tests/README.md).
- Dependency bumps, with any small code changes they need, can go in any PR. Give a bump its own PR only when it needs large code changes.

## Betas and release candidates

A [beta](./docs/reference/GLOSSARY.md) lets a downstream repo try breaking changes before they reach `main`; a [release candidate](./docs/reference/GLOSSARY.md) is optional, for when a beta needed large fixes. The `publish-pypi` job in `.github/workflows/ci.yml` publishes one to PyPI on every push to a pull request from `develop` or a `release/N` branch that carries the `pre-release` label, under the same condition that creates the pre-release tag. PyPI versions are permanent, and the job does not wait for the test or lint jobs, so the order below matters.

**The branches:**

```text
feature PRs ──squash──▶ develop
develop ──PR, pre-release label──▶ main        beta:              0.0.95b1.post3, then the final release
```

`develop` lives for one feature effort: create it from `main`, and delete it once it reaches `main`. To add a release candidate, open `release/N` from `develop` and its pull request into `main` instead: it publishes `0.0.95rc1.post3`.

**Publishing:**

1. Open the pull request (`develop` into `main` for betas, or `release/N` into `main` for release candidates) without the label and get CI green.
2. Add the `pre-release` label and rerun the ci workflow. That run publishes the first one.
3. From then on every push to the pull request publishes a new one, a merged ticket branch included. Remove the label to pause publishing, and add it again to resume.
4. To release, remove the label and squash-merge the pull request into `main`.

The version is zerv's as it comes: the next patch, then `b1` on `develop` or `rc` plus the branch number on `release/N`, then `post` plus the commit distance, for example `0.0.95b1.post3` or `0.0.95rc1.post3`. PEP 440 orders them beta, release candidate, final. Published versions have gaps. A beta or release candidate gets its git tag and no GitHub release.

**Pre-release lower bounds:** a lower bound that is itself a pre-release (`bakefile>=0.0.42a0`) makes uv accept pre-releases, so `uv lock --upgrade` in that repo takes a beta or release candidate unasked. Replace it with a final version in each repo that has one. Every other repo is safe: a final lower bound never resolves to a pre-release, and mise's `latest` skips them.

**Trying one in a repo:**

- Opt in with an exact pin in the project's dependencies: `bakefile[lib]==0.0.95b1.post3`. A stable global `bake` is enough, because it re-invokes under the `bakefile.py`'s Python and so runs the pre-release's code.
- Leave by changing the pin to `>=` the final version: `bakefile[lib]>=0.0.95`.
- For a global trial (the Global `bakefile.py`, or a repo that relies on the pipx copy), install the exact version: `mise use -g 'pipx:bakefile[extras=locked]@0.0.95b1.post3'`. Go back with the same command and `@latest`.

## CI caching

### GitHub Actions Cache Key Pattern

**Use a consistent cache key pattern to avoid race conditions and ensure proper cache isolation:**

```
<name>-<workflow>-<job>-<os>-[<matrix>...]-[<dep>...]-<run_id>-<run_attempt>
```

**Cache Key Components:**

| Component       | Purpose                                         | Example                          |
| --------------- | ----------------------------------------------- | -------------------------------- |
| `<name>`        | Identifies what's cached (unique per job)       | `venv`, `deps`, `cargo`          |
| `<workflow>`    | Isolates caches per workflow                    | `${{ github.workflow }}`         |
| `<job>`         | Isolates caches per job                         | `${{ github.job }}`              |
| `<os>`          | Isolates by operating system                    | `${{ runner.os }}`               |
| `[<matrix>...]` | Isolates by matrix dimensions (optional)        | `py${{ matrix.python-version }}` |
| `[<dep>...]`    | Invalidates when dependencies change (optional) | `${{ hashFiles('uv.lock') }}`    |
| `<run_id>`      | Unique per workflow run                         | `${{ github.run_id }}`           |
| `<run_attempt>` | Unique per retry attempt                        | `${{ github.run_attempt }}`      |

### Single Cache Step (Fast Dependencies)

For dependencies that are quick to reinstall (Python venv, bun):

**Use step-level env vars to reduce repetition and keep lines short:**

```yaml
jobs:
    test:
        strategy:
            matrix:
                os: [ubuntu-latest, windows-latest, macos-latest]
        runs-on: ${{ matrix.os }}

        steps:
            - name: cache-venv
              env:
                  CACHE_KEY_PREFIX: venv-${{ github.workflow }}-${{ github.job }}-${{ runner.os }}-py${{ matrix.python-version }}
                  CACHE_KEY_DEPS: ${{ hashFiles('uv.lock') }}
              uses: actions/cache@cdf6c1fa76f9f475f3d7449005a359c84ca0f306 # v5.0.3
              with:
                  path: ${{ github.workspace }}/.venv
                  key: ${{ env.CACHE_KEY_PREFIX }}-${{ env.CACHE_KEY_DEPS }}-${{ github.run_id }}-${{ github.run_attempt }}
                  restore-keys: |
                      ${{ env.CACHE_KEY_PREFIX }}-${{ env.CACHE_KEY_DEPS }}-${{ github.run_id }}-
                      ${{ env.CACHE_KEY_PREFIX }}-${{ env.CACHE_KEY_DEPS }}-
                      ${{ env.CACHE_KEY_PREFIX }}-
```

### Combined Cache Step (Multiple Related Paths)

For related caches that should be invalidated together:

**Use `hashFiles()` with multiple files to get a single combined hash:**

```yaml
jobs:
    pre-commit:
        runs-on: ubuntu-latest

        steps:
            - name: cache-deps
              env:
                  CACHE_KEY_PREFIX: deps-${{ github.workflow }}-${{ github.job }}-${{ runner.os }}-py${{ inputs.python_version }}
                  CACHE_KEY_DEPS: ${{ hashFiles('uv.lock', '.pre-commit-config.yaml') }}
              uses: actions/cache@cdf6c1fa76f9f475f3d7449005a359c84ca0f306 # v5.0.3
              with:
                  path: |
                      ${{ github.workspace }}/.venv
                      ~/.cache/pre-commit
                      ~/.cache/ruff
                      ~/.bun/install/cache
                  key: ${{ env.CACHE_KEY_PREFIX }}-${{ env.CACHE_KEY_DEPS }}-${{ github.run_id }}-${{ github.run_attempt }}
                  restore-keys: |
                      ${{ env.CACHE_KEY_PREFIX }}-${{ env.CACHE_KEY_DEPS }}-${{ github.run_id }}-
                      ${{ env.CACHE_KEY_PREFIX }}-${{ env.CACHE_KEY_DEPS }}-
                      ${{ env.CACHE_KEY_PREFIX }}-${{ hashFiles('uv.lock') }}-
                      ${{ env.CACHE_KEY_PREFIX }}-
```

### Split Restore and Save for Expensive Caches

For caches that are **slow to create** (Rust compilation, large builds), use split restore/save steps to ensure cache is saved even if intermediate steps fail:

```yaml
jobs:
    build:
        runs-on: ${{ matrix.os }}
        env:
            CARGO_CACHE_PATH: |
                ~/.cargo/registry
                ~/.cargo/git
                target

        steps:
            # 1. Restore cache (fails gracefully if not found)
            - name: restore-cache-cargo
              id: restore-cache-cargo
              env:
                  CACHE_KEY_PREFIX: cargo-${{ github.workflow }}-${{ github.job }}-${{ runner.os }}
              uses: actions/cache/restore@cdf6c1fa76f9f475f3d7449005a359c84ca0f306 # v5.0.3
              with:
                  path: ${{ env.CARGO_CACHE_PATH }}
                  key: ${{ env.CACHE_KEY_PREFIX }}-${{ hashFiles('**/Cargo.lock') }}-${{ github.run_id }}-${{ github.run_attempt }}
                  restore-keys: |
                      ${{ env.CACHE_KEY_PREFIX }}-${{ hashFiles('**/Cargo.lock') }}-

            # 2. Build step (may fail, but cache will still be saved)
            - name: build
              run: cargo build --release

            # 3. Save cache (runs even if build fails)
            - name: save-cargo-cache
              if: always()
              uses: actions/cache/save@cdf6c1fa76f9f475f3d7449005a359c84ca0f306 # v5.0.3
              with:
                  path: ${{ env.CARGO_CACHE_PATH }}
                  key: ${{ steps.restore-cache-cargo.outputs.cache-primary-key }}
```

**When to use split restore/save:**

| Cache Type   | Use Split? | Reason                                           |
| ------------ | ---------- | ------------------------------------------------ |
| Rust cargo   | ✅ Yes     | Compilation is expensive - save partial progress |
| Large builds | ✅ Yes     | Don't waste hours of build time                  |
| Python venv  | ❌ No      | `uv sync` is fast enough                         |
| bun deps     | ❌ No      | `bun install` is relatively fast                 |

### Cache Step Placement

**Correct order for cache steps:**

```yaml
steps:
    # 1. ALWAYS FIRST - Need code to know what to cache
    - name: checkout
      uses: actions/checkout@...

    # 2. Tool setup with built-in caching
    - name: setup-uv
      uses: astral-sh/setup-uv@...
      with:
          enable-cache: true # Handles ~/.cache/uv

    # 3. YOUR cache - Restore if exists
    - name: cache-deps
      uses: actions/cache@...
      with:
          path: .venv
          key: ...

    # 4. Install - Uses cache if available, creates if not
    - name: install-dependencies
      run: uv sync --all-extras --all-groups --frozen
```

### Naming Convention

Keep step name and cache prefix consistent:

| Step Name     | Key Prefix |
| ------------- | ---------- |
| `cache-venv`  | `venv-`    |
| `cache-deps`  | `deps-`    |
| `cache-cargo` | `cargo-`   |

### Key points:

- Use **full commit SHA** (not `@v4`) for security - version tags can move
- Each cache in a job must have a unique `<name>` to avoid collisions
- `run_id` + `run_attempt` ensure cache can be saved after every run (no cross-run exact hits)
- `restore-keys` provide fallback to older caches by removing elements from the back
- Multiple caches per job are allowed and recommended for different purposes
- For split pattern: use `if: always()` on save step, reference `steps.<id>.outputs.cache-primary-key`
- Use **step-level `env:`** for cache key prefixes to access `runner.os` and `hashFiles()` while keeping lines short
- Use **job-level `env:`** only for truly static values (cache paths, fixed OS names)
- Use `hashFiles('file1', 'file2')` with **comma-separated files** to get a single combined hash (shorter cache keys)
- The `id:` field cannot use expressions - must be static strings
