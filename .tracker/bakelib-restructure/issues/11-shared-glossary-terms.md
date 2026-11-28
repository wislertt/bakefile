# 11: Shared glossary terms from Spaces

Type: grilling

Status: open

Blocked by: None

## Question

Should bakelib manage a shared part of a project's `GLOSSARY.md`, with each Space adding its terms, and if so how?

Raised in [Which new Spaces bakelib will ship](05-new-spaces-in-bakelib.md): many repos will share language, and bakefile could carry it. The idea: `GLOSSARY.md` as a managed file, the repo's own terms in an editable block, Spaces adding entries through a template hook (`FactorySpace` adds Spec, Ticket, Map; `BaseSpace` adds `bakefile.py`).

Evidence (2026-11-28): the user's repo glossaries share almost nothing today (only **Harness**, in agent-home and ai-coding-crash-course); each is its repo's own domain. The shared vocabulary lives in the course glossary (`cohort-005-project/course/GLOSSARY.md`): Spec, Ticket, Map, Frontier, Software factory, Runner.

To grill:

- The domain-modeling skill edits `GLOSSARY.md` anywhere, so edits outside the editable block show as drift.
- Existing glossaries are headerless, so taking one over needs `mc sync --force` ([ADR 0009](../../../docs/adr/0009-no-adoption-of-headerless-files.md)).
- The skill defines the glossary as domain language; workflow terms (Ticket, Map) may belong to the skills, not each repo's glossary.
