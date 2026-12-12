# 04: Rust Library

Status: ready-for-agent

**What to build:** A Rust Library runs `bake deploy --registry crates --version V`, which bumps the version files around `cargo publish`, since cargo packs from source; `bake build --target T` adds the Rust target itself. Tokens and dry runs follow ticket 03. See the spec's "Versions".

**Blocked by:** 03

- [ ] `RustLibSpace`'s `deploy` takes `--version` and runs `cargo publish` inside the version bump context
- [ ] `bd --version` passes the version to both members for a Rust Library
- [ ] `deploy --dry-run` runs `cargo publish --dry-run` with no token; `-n` only prints
- [ ] With no token outside GitHub Actions, `deploy` fails with the "No token" message; a token (from `--token`, `BAKE_PUBLISH_TOKEN` or the auth action's output) uploads
- [ ] crates.io's "already exists" counts as success
- [ ] `RustSpace`'s `build --target T` has a step that adds the Rust target; with no target it is left out
- [ ] Tests at the commands seam cover the above
