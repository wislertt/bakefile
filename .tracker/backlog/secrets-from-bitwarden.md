# Secrets from one source: Bitwarden

Status: needs-triage

Raised on 2026-12-11 while planning P0 of e2e-data-platform-in-a-box. Needs a grilling before any spec.

## Problem

- Every repo keeps its own secrets in GitHub by hand: zerv, bakefile and leetcode-py each hold publish tokens, set through the GitHub UI or `gh secret set`. Nothing records which secrets a repo needs, where each value comes from, or when it was last rotated.
- Rotating a token means finding every repo that uses it and pasting the new value into each.
- New repos add more: e2e-data-platform-in-a-box will need a Docker Hub read token (optional, for its image mirror) and a Claude API key in its `p` GitHub Environment (P4).

## Idea

- Bitwarden Secrets Manager holds every value. Repos read from it, never from values pasted into GitHub.
- Each repo declares the secrets it needs (name, purpose, where it is used) in one place, as code. The e2e repo already plans this list as its seam: secrets are read as environment variables named in one file, so wiring Bitwarden in later only fills those variables.
- CI gets values from Bitwarden at run time, so GitHub holds a single seed secret per repo (the Bitwarden access token) instead of one per value.
- Setting up the seed secret is code too: a `bake` step that writes it with `gh` from a machine where the Bitwarden CLI is logged in.
- Rotation runs from the dotfiles repo: rotate the value in Bitwarden once, and every repo picks it up on its next run, with no per-repo paste.

## Open questions

1. Bitwarden Secrets Manager's free tier limits (projects, machine accounts, secrets) and whether they cover all repos. Not yet checked.
2. How CI reads values: Bitwarden's GitHub Action (`bitwarden/sm-action`), the `bws` CLI in a step, or a bakelib helper around either. Check what is maintained.
3. Secrets that must live in a GitHub Environment behind approval (the e2e repo's Claude key in `p`): does fetching from Bitwarden keep the approval gate meaningful, or does the seed token move into the Environment?
4. Local runs: `bake` reads from Bitwarden through the CLI, from a gitignored `.env`, or both, with which one winning.
5. Where the declaration lives and its format: a file managed by a Factory, a Space setting, or both. Whether a lint check fails when code reads a secret the declaration does not list.
6. Rotation: which tokens can be rotated by API (PyPI, crates.io, npm, Docker Hub) and which need a manual step, so the dotfiles task knows where it must stop and ask.
7. What the e2e repo's interim `bakelib_next/` holds that should port here (its GitHub settings task currently sets no secrets).

## Related

- e2e-data-platform-in-a-box plan, P0: no secrets needed; all secret names in one list as the seam for this work.
