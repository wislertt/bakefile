# Shared glossary in its own managed file

When a Factory supplies glossary topics, bake writes their terms into their own fully managed file, the **Shared glossary**, listed with the project's hand-written glossaries in a managed `GLOSSARY-MAP.md`. bake never reads or writes the project's own glossary. `BaseFactory` supplies no topics, so by default no Shared glossary is written: bake's own words are tooling, not a project's domain, and each is defined in the Steering file that uses it.

Every Factory project is multi-context in the domain-modeling sense: `AGENTS.md` points to the managed `docs/agents/domain.md`, which points to `GLOSSARY-MAP.md`, the file the domain-modeling skill reads to find more than one glossary.

## Considered Options

- **Managed `GLOSSARY.md` with an editable block for the project's terms.** Rejected: taking over an existing glossary needed `mc sync --force`, every project term sat in `bake.lock` as one large value that any term edit rewrote, and `TemplateSuite` had to write one template at several paths.
- **Shared terms as a user-level skill.** Rejected: nothing is written into the project, so projects do not carry the same definitions and agents without the skill never see them.
