# 11: Shared glossary terms from Spaces

Type: grilling

Status: resolved

Blocked by: None

## Question

Should bakelib manage a shared part of a project's `GLOSSARY.md`, with each Space adding its terms, and if so how?

Raised in [Which new Spaces bakelib will ship](05-new-spaces-in-bakelib.md): many repos will share language, and bakefile could carry it. The idea: `GLOSSARY.md` as a managed file, the repo's own terms in an editable block, Spaces adding entries through a template hook (`FactorySpace` adds Spec, Ticket, Map; `BaseSpace` adds `bakefile.py`).

Evidence (2026-11-28): the user's repo glossaries share almost nothing today (only **Harness**, in agent-home and ai-coding-crash-course); each is its repo's own domain. The shared vocabulary lives in the course glossary (`cohort-005-project/course/GLOSSARY.md`): Spec, Ticket, Map, Frontier, Software factory, Runner.

To grill:

- The domain-modeling skill edits `GLOSSARY.md` anywhere, so edits outside the editable block show as drift.
- Existing glossaries are headerless, so taking one over needs `mc sync --force` ([ADR 0009](../../../../docs/adr/0009-no-adoption-of-headerless-files.md)).
- The skill defines the glossary as domain language; workflow terms (Ticket, Map) may belong to the skills, not each repo's glossary.

## Answer

Resolved by grilling (2026-11-28). **Yes: a Factory renders the shared language from code**, so repos stop copying definitions by hand or regenerating them with an LLM. Decided for scale, not today's adoption.

**Only Factories.** `BaseFactory` owns the glossary, not `BaseSpace`: the glossary is a Factory concept, and words most Spaces would add (wheel, lockfile) are general programming concepts that fail the glossary format's "specific to this context" rule. Company terms come from a company subclass of the Factory.

**Four levels, one Python tree mirroring the files.** A frozen dataclass per level below the map:

- Map: `GLOSSARY-MAP.md`, derived from the contexts dict, no class. Rendered only when there are two or more contexts (Matt's single-context default); it appears on the sync after a second context is declared and is deleted when it goes. Its `## Relationships` section is an editable block the repo writes.
- File: `GlossaryContext(name, path, description, topics)`, one `GLOSSARY.md`. Every declared context is a managed file: header, title and description from Python, an editable `terms` block for the repo's own terms (where domain-modeling writes), then the placed topics under "Shared language".
- Topic: `GlossaryTopic(name, terms)`, one `###` subheading, with `with_term` (replaces a same-named term, else appends) and `without_term`. Named after the terminology standards' "subject field" (TBX, ISO/TS 24634); Matt's format has no name for the grouping ("group terms under subheadings"), and DITA's `glossgroup` is structural (per letter). "Context" stays Matt's word for a whole glossary file.
- Term: `GlossaryTerm(name, definition, avoid)`, in Matt's format (upstream now also bolds other glossary terms inside a definition).

**Two hooks on `BaseFactory`:**

- `_get_glossary_topics() -> dict[str, GlossaryTopic]`: the catalogue, what each topic says. `BaseFactory` gives the Factory topic; slot variants and company Factories add or change topics through `super()`.
- `_get_glossary_contexts() -> dict[str, GlossaryContext]`: where topics appear. Contexts hold topic objects picked from the catalogue, so a context has many topics, and contexts may share topics, differ, or hold none, as the user decides. Default: one root context at `GLOSSARY.md` holding every catalogue topic, read at call time so a subclass's topic lands there with no placement.
- Two contexts at one path raise at load. A catalogue topic placed nowhere is fine. A wrong topic name is a plain `KeyError` in the user's code.

**The shared section is one `bakefile.*` value per file**, re-rendered on every write: a hand edit is reverted with a note and `bake lint` reports drift. One definition per term everywhere, changed only in code. Rejected: shared terms as template text extended through ADR 0007 `insert`/`edit` (text, not structure; needed the unbuilt `edit()`; hand edits needed `--force`), and editable inserts (copies diverge per repo).

**Updating a shared term**, three routes. The "Shared language" heading carries a one-line comment naming A and B, so no glossary-specific lint message is needed.

- A, this repo now: override `_get_glossary_topics()` in `bakefile.py` with `with_term`, `mc sync`, commit. A stopgap carries a `# TODO` to upstream it, deleted once B ships.
- B, every repo: change the term in the package that owns it (bakelib for Factory concepts, the company package for org terms), release; Renovate bumps, `bake update` or `setup-dev` re-renders, lint shows drift until then.
- C, a hand edit (usually an agent): drift in lint, reverted on sync. The Factory's `docs/agents/domain.md` tells agents to write repo terms in the editable block and change shared ones through A or B.

**No shadow check**: a repo term in the editable block with the same name as a shared term is not detected. Too opinionated for its cost.

**Takeover**: existing glossaries are headerless, so each managed context file is taken over once with `mc sync --force` and its terms pasted back into the `terms` block (ADR 0009). Part of the upgrade path fog on the map.

**Out of this ticket**: the wording of the Factory topic's terms (spec work; Matt's own glossary prefers **Issue** and avoids "ticket" except **Decision ticket**).

**Glossary:** **Shared language**, **Glossary context** and **Glossary topic** added to `GLOSSARY.md`.
