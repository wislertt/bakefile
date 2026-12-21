# 14: Restore the full test matrix

Status: resolved

**Blocked by:** None (can start immediately).

## What to build

Comment 1 of [`recording-redesign.md`](../recording-redesign.md): CI tests every OS and Python on every pull request, an integration branch's included. Revert bakefile's own lighter matrix from commit 82cc9faa: the `os` and `python-version` expressions of the `test`, `test-integration` and `test-e2e` jobs in `.github/workflows/test.yml` (a managed file, so through its template blocks and `bake mc sync`), and the `_get_ci_test_matrix()` override in `bakefile.py`. Remove the `test_os_axis` editable block and the lighter-matrix recipe in `docs/site/bakelib/managed-content.mdx` too (decision 23).

## Acceptance criteria

- [x] `.github/workflows/test.yml` runs `test`, `test-integration` and `test-e2e` on `["ubuntu-26.04", "windows-2025", "macos-26"]` and `inputs.python_versions`, with no `github.base_ref` condition.
- [x] `bakefile.py` has no `_get_ci_test_matrix()` override.
- [x] `bake mc sync` leaves no diff and `bake.lock` matches.
- [ ] A pull request into `beta/2/dora-redesign` runs the full matrix (seen in its checks).

## Tests

- The existing managed-content tests and `.expected` snapshots pass, regenerated without the `test_os_axis` block.

## Comments

- 2026-12-21: done in commit 134364b9 on `beta/2/dora-redesign`. `test.yml` has no `base_ref` condition, `bakefile.py` no override, and `bake lint`'s managed-content drift check passes. The last box stays open: 134364b9 is not on the remote yet, so no pull request has run the matrix.
