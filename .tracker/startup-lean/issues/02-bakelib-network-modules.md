# 02: Load bakelib's network modules only where used

Status: ready-for-agent
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), "Network modules in bakelib".

## What to build

`urllib.request`, `urllib.error` and `http.client` load only in the code that fetches a gitignore template or turns a managed-content file URL into a path, not when bakelib is imported. Every bakelib run that fetches nothing stops loading them. Behaviour, errors and exception types stay the same.

## Acceptance criteria

- [ ] Blocklist entry in this commit: a bakelib `bake --help` loads neither `urllib.request` nor `http.client`.
- [ ] Gitignore sync and file-URL resolution behave as before, including their error paths (existing tests pass, on Windows too).
- [ ] Module counts and a paired timing for a bakelib `bake --help` before and after recorded in the comments (review measured 22 modules, 10 to 18ms).

## Comments
