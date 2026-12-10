---
status: accepted
---

# Shared glossary in its own managed file

A Factory writes the terms every project shares into their own fully managed file, the **Shared glossary**, listed with the project's hand-written glossaries in a managed `GLOSSARY-MAP.md`; bake never reads or writes the project's own glossary. The first build managed `GLOSSARY.md` itself and kept the project's terms in one editable block, which needed `mc sync --force` to take over an existing glossary, stored every project term in `bake.lock` as one large value (about 330 lines for bakefile) that any term edit rewrote, and taught `TemplateSuite` to write one template at several paths. A separate file avoids all three, and `GLOSSARY-MAP.md` is the file Matt Pocock's domain-modeling skill already reads to find more than one glossary.

## Considered Options

- **Managed `GLOSSARY.md` with an editable `terms` block** (the first build, `0d938eb`). Rejected for the takeover, the lock growth and the template-suite change above.
- **Shared terms as a user-level skill**, the way Matt ships his software-factory vocabulary. Rejected: nothing is written into the project, so projects do not carry the same definitions and agents without the skill never see them.

## Consequences

- Every adopting project becomes multi-context in the domain-modeling sense, so the managed `docs/agents/domain.md` and the `AGENTS.md` Domain docs paragraph point to `GLOSSARY-MAP.md`.
- A grilling session may try to add terms to the Shared glossary; its managed header and map entry say to add them to the project's own glossary, and the next `mc sync` reverts any edit.
- No check stops a project term from repeating a shared one (v1); a project removes its duplicates by hand.
- `BaseFactory` ships no terms: bake's own words are tooling, not a project's domain, and each is defined in the Steering file that uses it. bake writes the Shared glossary and its map line only when a Factory supplies a topic, such as a company Factory sharing business terms.
