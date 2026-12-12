# 06: Rename bootstrap secret to seed secret

Status: resolved

**What to build:** Breaking rename to the glossary's **Seed secret**: `fnox_bootstrap_secrets` becomes `fnox_seed_secrets`, and the setup-dev step, bakefile's own `bakefile.py`, docs, tests and messages say seed secret. No alias, no Migration. Behaviour is unchanged. ADR-0003 keeps its wording.

**Blocked by:** None (can start immediately)

- [x] No `bootstrap` naming for this concept remains in bakefile's code, docs, tests or output (ADR-0003 aside)
- [x] Existing fnox tests pass under the new names
