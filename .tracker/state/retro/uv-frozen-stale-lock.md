# `uv lock` with `UV_FROZEN=1` leaves a stale lock

Label: Navigation
Seen: 2026-12-24

With `UV_FROZEN=1`, `uv lock --check` still checks the lock, but `uv lock` leaves a stale one unchanged and exits 0, so the `uv-lock` lint step fails until the variable is unset or the lock is updated.

Fix: one sentence in `CONTRIBUTING.md`: unset `UV_FROZEN` before `uv lock`.
