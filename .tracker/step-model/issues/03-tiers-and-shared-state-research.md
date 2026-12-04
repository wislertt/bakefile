# 03: Tiers and shared state of today's steps

Type: research

Status: resolved

## Question

For every step bakelib's setup-dev and update run today (platform tools, tools, project, in every Space), and the overrides in zerv, portfolio, leetcode-py and run-abc: what does it write and where (machine-wide, the repo's toolchain, the repo folder)? Does it differ per repo (for example a Brewfile or a Space-specific tool like rustup)? Does the tool lock itself and wait on a concurrent run (uv, cargo), or fail (brew)? Specifically, does `_add_mise_tools` / `install_mise_tools` write global or per-project mise config? The answer feeds each step's tier, edges, `lock=` and `machine_lock=`.

## Answer

Full table and sources: [research/tiers-and-shared-state.md](../research/tiers-and-shared-state.md).

- Tiers do not match reach. platform is machine-wide (brew). tools is mostly machine-wide (mise installs, uv tool and python dirs, rustup), but it also writes the repo (`mise use`, `git submodule update`). project is mostly the repo, but Rust's update runs `rustup update` there, so `update -ff` still touches `~/.rustup`.
- `_add_mise_tools` writes the project's mise config: `mise use` without `-g` targets the nearest config. A child folder with no config of its own probably writes its parent's file (open question). `install_mise_tools` installs into mise's machine-wide dir.
- How each tool handles a concurrent run:
    - Waits on its own lock: mise, uv (5 min timeout), cargo, and the pre-commit store.
    - Fails at once: Homebrew (per-formula lock and `brew update` lock).
    - No lock, so runs race: rustup, `pre-commit install` and `autoupdate`, and npm or bun on one `node_modules`.
- Suggested locks:
    - `machine_lock` for correctness: `brew`, `rustup`, and the prompting machine steps (fnox age key, gcloud auth).
    - None needed for the repo steps.
    - Interactive steps (brew sudo, gcloud, fnox) need to run alone.
- Per-repo differences come from the Space mix and `_get_mise_tools`. No Brewfile is used. zerv, portfolio and leetcode-py do not override setup-dev or update. run-abc adds gcloud and keyring setup to tools, and fans children out with `-ff` in parallel.
