# No warning when both Rust pin files exist and the two tools read different ones

Status: needs-triage

Label: Information access. Sighting: 2026-12-24. Wrong result, so it does not wait for a count.

`_warn_about_a_legacy_pin` in `src/bakelib/spaces/rust/space.py` returns early when `rust-toolchain.toml` exists, so it warns only when the older `rust-toolchain` is there alone. With both files in one folder, rustup takes `rust-toolchain` while mise 2026.12.15 reads `rust-toolchain.toml`, so the two can install and run different toolchains with no message.
