# 10: `bws` in FnoxSpace, and the secrets docs

Status: ready-for-agent

**What to build:** `bws` joins `FnoxSpace`'s mise tools and required CLI tools, so the Bitwarden provider works locally and in CI. The secrets docs state "OIDC where offered, Bitwarden otherwise", the seed-secret flow (setup-dev reports, `setup-fnox` stores), one fnox provider per Bitwarden project (`bw-ci`, `bw-personal`), the job-level CI pattern for `FNOX_BWS_ACCESS_TOKEN`, the gated GitHub Environment variant, the Bitwarden layout with its blast-radius rule, the secret naming pattern, and "plain value, metadata in the note". The Spaces page uses the new name.

**Blocked by:** 08, 09

- [ ] `bws` is in FnoxSpace's mise and required CLI tools, with tests
- [ ] Docs cover every item above and no managed workflow wires the seed secret
- [ ] `bake lint --all-tiers` passes on the docs
