# Renovate bumps `rust-toolchain.toml` without `mise.lock`

Label: Automated checks
Seen: 2026-12-28

Renovate changes `channel` in `rust-toolchain.toml` but not `mise.lock`, so `mise install --locked` fails in CI (seen in zerv). The managed `renovate.json5` has no rule for it, and the warning of `rust-version-check` (`src/bakelib/spaces/rust/space.py`) names only `rust-toolchain.toml`.

Fix: the warning also names `mise lock rust`. A Renovate rule goes in the repo's own `<repo>` block of `renovate.json5` first.
