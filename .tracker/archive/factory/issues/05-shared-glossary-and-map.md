# 05: Shared glossary and glossary map

Status: resolved
Blocked by: 04

Spec: [../spec.md](../spec.md), "Shared glossary" (stories and decisions); [ADR 0023](../../../../docs/adr/0023-shared-glossary-in-its-own-file.md).

## What to build

`bake mc sync` writes the **Shared glossary** (`docs/reference/SHARED-GLOSSARY.md`, fully managed, header telling agents to add terms to the repo's own glossary) and `GLOSSARY-MAP.md` (managed: the Shared glossary entry with the same note, then an editable block for the repo's own contexts, defaulting to the root `GLOSSARY.md`). bake never reads or writes the repo's own glossary.

Terms come from `GlossaryTerm` and `GlossaryTopic` (exported from `bakelib.factories` only; `with_term` replaces or appends, `without_term` removes, both return a new topic) through an overridable topic hook on `BaseFactory`. Default topics: **Bakefile** (Bakebook, Space, Managed file, Editable block, intro pointing to the bakefile docs site) and **Factory** (Factory, Factory slot with Matt's slot list, Ticket tracker). A child adds topics through `super()`; dropping a topic is an override without `super()`. `docs/agents/domain.md` and the Domain docs paragraph are rewritten for the map layout.

bakefile adopts it: its glossary moves to `docs/reference/GLOSSARY.md`, the map's block lists it, pointers in `AGENTS.md` `body` and `CODING_STANDARDS.md` follow, and its entries for terms now in the Shared glossary are removed. No multi-context rendering, no collision lint, no `TemplateSuite` multi-path support.

## Acceptance criteria

- [x] Main seam: default topics rendered; `with_term` replace and append; `without_term`; a child topic through `super()`; a topic dropped by override; the map's editable block survives a re-sync and a `--force` takeover of an existing map.
- [x] Term definitions follow the glossary format (one or two sentences, `_Avoid_` line, no implementation details); wording reviewed by the operator.
- [x] Template suite: expected files for the Shared glossary, the map and the updated `domain.md` and `AGENTS.md`.
- [x] Live 1: on bakefile, `bake mc sync`; the Shared glossary and map appear, the moved glossary's text is unchanged apart from removed duplicates, and no term is defined twice. Diff in Comments.
- [x] Live 2: hand-edit a shared term; `bake lint` reports it; `bake mc sync --force` (or `git restore`) restores it.
- [x] Live 3: a `bakebook2` adding one topic and dropping one term; the synced Shared glossary shows exactly that.
- [x] Perf: `bake bench-startup` help scenario, trunk first; fail above 5% regression. Report `bake.lock` size before and after. Numbers in Comments.
- [x] Factories docs page covers the Shared glossary.

## Comments

2026-12-07, implementer (branch `factory-05`): built test-first; remaining for the operator: the term wording review (and the open questions below). Live 2 is met only with `--force` (see there).

**Design.** `GlossaryTerm(name, definition, avoid=None)` and `GlossaryTopic(name, terms=(), intro=None)` are frozen dataclasses in `src/bakelib/factories/glossary.py`, exported from `bakelib.factories` only. `BaseFactory._get_glossary_topics()` returns `[BAKEFILE_TOPIC, FACTORY_TOPIC]`; `_shared_glossary()` inserts each rendered topic at template hook `topics` of `managed/shared-glossary.md` (so the expected file is `shared-glossary.md@BaseFactory.expected`, BaseFactory being the least-derived declaring class). `without_term` of a name the topic lacks raises `ValueError` (a typo or an upstream rename fails loudly). `GLOSSARY-MAP.md` comes from `managed/glossary-map.md`, one block named `repo` (the catch-all convention), declared with `take_over_into("repo")`.

**Engine change (small, for story 32).** `take_over_into(<block>)` on `--force` now also drops the hand file's leading lines that equal a fixed line written right above the block, so agent-home's map keeps only its entries in `repo` instead of repeating `# Glossary Map` / `## Contexts`. AGENTS.md is unaffected (only a marker line sits above `body`). Test: `test_managed_content.py::TestTakeover::test_force_drops_the_hand_copy_of_the_fixed_lines_above_the_takeover_block`. Docs: `managed-content.mdx` "Taking a hand file over into a block"; ADR 0009 amendment extended.

**Decision: bakefile keeps its sharper Space and Managed file.** bakefile's own entries named `BaseSpace`, the `Space` class-name suffix and where managed files live; the shared wording drops those (no implementation details). So `bakefile.py` overrides `_get_glossary_topics()` and puts its previous text for those two terms back through `with_term`, which means bakefile's Shared glossary shows them and no information is lost. Drop the override to use the shared wording instead.

**Tests.** `uv run pytest tests/unit` 4833 passed, 1 skipped, 3 xfailed (80 s). New in `tests/unit/bakelib/factories/test_factory.py`: `TestSharedGlossary` (default topics, `with_term` replace in place, append, `without_term`, missing term fails, child topic through `super()`, topic dropped by override), `TestGlossaryMap` (default entry, repo glossary never written, block survives re-sync, `--force` takeover keeps an existing map's entries), `TestLint::test_lint_reports_a_hand_edit_to_the_shared_glossary`. Template suite regenerated: new `glossary-map.md`, `shared-glossary.md@BaseFactory`, changed `domain.md` and both composed `agents.md`. Import budget test passes (`bakelib.factories` still unused by common Spaces). `bake lint` passes.

**Live 1.** `bake mc sync` on bakefile (after `git mv GLOSSARY.md docs/reference/GLOSSARY.md`): `✓ AGENTS.md: written`, `✓ GLOSSARY-MAP.md: written`, `✓ docs/agents/domain.md: written`, `✓ docs/reference/SHARED-GLOSSARY.md: written`; second sync `✓ managed content up to date`. The AGENTS.md `body` pointer edit had to come after the template upgrade (editing both at once fails relock with a mismatch, existing engine behaviour), then a second sync recorded it. Map block set to `- [bakefile](./docs/reference/GLOSSARY.md): bakefile's own terms (...)`. `git diff -M --stat`: `GLOSSARY.md => docs/reference/GLOSSARY.md | 28 ----`, removing exactly Bakebook, Space, Managed file, Editable block, Factory, Factory slot, Ticket tracker (4 lines each, nothing else changed). Terms defined twice across both files: none between the Shared glossary and the repo glossary; `Git hook`, `Hook tool`, `Hook script` are still each defined twice inside the repo glossary (pre-existing, see open questions). Pointers moved: `AGENTS.md` body, `CONTRIBUTING.md:7` and `:14`, `docs/reference/architecture.md:3`; `docs/agents/domain.md` follows the template. `CODING_STANDARDS.md` has no glossary pointer.

**Live 2.** Hand edit `A class that holds` -> `A thing that holds` in `docs/reference/SHARED-GLOSSARY.md`; `bake lint`: `✗ managed-content-drift  exit 2` with `✗ docs/reference/SHARED-GLOSSARY.md: expected 'A class that holds commands ...', but line 12 is 'A thing that holds commands ...'; ... run bake mc sync --force to overwrite it`. Plain `bake mc sync` refuses (`✗ nothing written`, the same message); `bake mc sync --force` restores it (`✓ docs/reference/SHARED-GLOSSARY.md: written`), then `managed content up to date`. This is the engine's rule for any hand edit to fixed text (exit 2, not drift exit 1, and `--force` to restore), so the criterion's "`bake mc sync` restores it" holds only with `--force`. Left unticked for the operator: accept `--force`, or make a file with no editable block restore on plain sync (an engine policy change, ADR 0009 territory).

**Live 3.** TEMP `bakebook2 = Trybook(sub_bakebooks=["examples/*"])`, a `MyBakebook` subclass returning `[bakefile.without_term("Editable block"), *rest, billing]`; `bake -b bakebook2 mc sync` -> `✓ docs/reference/SHARED-GLOSSARY.md: written`, diff:

```diff
--- /tmp/f05-shared.before	2026-12-07 15:20:52
+++ docs/reference/SHARED-GLOSSARY.md	2026-12-07 15:21:00
@@ -20,10 +20,6 @@
 A file a Space renders from a template, where the project edits only the editable blocks. It belongs either at the repo root (the default, managed only by the Root bakebook) or in the bakebook's own directory.
 _Avoid_: generated file, template file, managed block

-**Editable block**:
-A marked part of a managed file whose content the repo owns, kept across template upgrades.
-_Avoid_: hole, editable (as a noun), region, managed block
-
 ## Factory

 **Factory**:
@@ -37,3 +33,11 @@
 **Ticket tracker**:
 The Factory slot where tickets live, and the factory's human interface: humans schedule work by filing tickets and talk to agents in their comments.
 _Avoid_: issue tracker
+
+## Billing
+
+Terms every service of ours shares.
+
+**Invoice**:
+A request for payment.
+_Avoid_: bill
```

TEMP block removed and `bake mc sync` restored the file (byte-identical).

**Perf.** `bake bench-startup -s help -a ref:factory -b checkout` (trunk `0b02c7bf` first), total median: 499 vs 549 ms (15 rounds), 689 vs 729 ms (40 rounds), 429 vs 416 ms (40 rounds). The machine was noisy (trunk itself ranged 429 to 689 ms; p10 equal within 15 ms), runs disagree in sign, and the help scenario's `PythonLibSpace` bakefile never imports `bakelib.factories` (import budget test) or calls the changed engine method, so no regression attributable to this change. `bake.lock`: 11973 bytes / 75 lines before, 12550 bytes / 84 lines after (new entries `GLOSSARY-MAP.md` with `editable.repo`, `docs/reference/SHARED-GLOSSARY.md` hash only; AGENTS.md `body` updated).

**Open questions for the operator.**

1. `docs/reference/GLOSSARY.md` (moved unchanged apart from the removed duplicates) defines `## Git hooks` twice with conflicting definitions of Git hook, Hook tool and Hook script (sections at about lines 168 and 313 after the move). Not resolved here; pick one.
2. Live 2: plain `bake mc sync` versus `--force` (above).
3. Wording below.

**Shared glossary text for review** (as bake writes it for a downstream repo; bakefile's own copy swaps in its old Space and Managed file text):

```markdown
# Shared glossary

The terms every repo built with the bakefile Factory shares, written by bake from `bakefile.py`. Do not edit or add terms here: `bake mc sync` reverts any change. Add new terms to this repo's own glossary, listed in `GLOSSARY-MAP.md`.

## Bakefile

The words for this repo's `bakefile.py` and the files bake manages. The rest of bakefile's vocabulary is on its docs site, https://bakefile.wisl.dev.

**Bakebook**:
A class that holds commands and variables, so tasks can be composed, inherited and reused. A `bakefile.py` exposes one.
_Avoid_: recipe, task class, bake book

**Space**:
A reusable Bakebook for one concern or project type, such as a Python library or the Factory, which a repo's Bakebook builds on to get its commands and files.
_Avoid_: recipe, template, plugin

**Managed file**:
A file a Space writes from its template, the same in every repo that uses the Space; the repo edits only its editable blocks, and bake reverts any other edit.
_Avoid_: generated file, template file

**Editable block**:
A marked part of a managed file whose content the repo owns, kept across template upgrades.
_Avoid_: hole, editable (as a noun), region, managed block

## Factory

**Factory**:
The automated pipeline that turns tickets into merged pull requests through agent runs with no human driving, built from swappable parts such as the ticket tracker, git host, runner and orchestrator. Setting one up in a project starts with the files that tell agents how the project works.
_Avoid_: software factory (in names), agent pipeline, orchestrator (one part of a factory)

**Factory slot**:
One swappable part of a Factory (ticket tracker, ticket source, git host, orchestrator, runner, observability platform), filled in a project by exactly one variant. The agent harness and the model are not slots.
_Avoid_: plugin, adapter, component, provider, service

**Ticket tracker**:
The Factory slot where tickets live, and the factory's human interface: humans schedule work by filing tickets and talk to agents in their comments.
_Avoid_: issue tracker
```

Map entry: `- [Shared glossary](./docs/reference/SHARED-GLOSSARY.md): the terms every repo built with the bakefile Factory shares, managed by bake; add new terms to one of this repo's own glossaries below, never to it`. Domain docs paragraph: "Multi-context: `GLOSSARY-MAP.md` lists this repo's own glossaries and the Shared glossary, which bake manages; add new terms to this repo's own glossary. See `docs/agents/domain.md`."

### Review fixes (factory-review)

- `agents.md` ends in a catch-all editable block `repo`; bakefile's `AGENTS.md` and `bake.lock` resynced.
- New managed sync seam: `_get_managed_sync_steps()` on `BaseSpace` (dict of name to `fn(*, dry_run, force)`), run after every sync (`mc sync`, setup-dev, update). `BaseFactory` adds `claude-md-link` there instead of overriding `_run_managed_sync`; CODING_STANDARDS seam row and `managed-content.mdx` name it.
- GitHub variant: `local-markdown-with-github-issue-tracker.md` removed. `local-markdown-issue-tracker.md` gains an editable block `intro` (title and opening paragraph) and a template hook `other_trackers` above `repo`; the variant sets the `intro` default and inserts the GitHub section from `tracker/github-issues.md` (outside `managed/`). bakefile's `issue-tracker.md` changed only by the `(editable) title and intro` marker line. Issue tracker skill text shares its fragments.
- `github_issues_repo` defaults to `None`; still fails at load when unset.
- Deduplicated: `_claude_md_link_problem()` shared by link and lint check (sync's refusal now names the problem, e.g. "a regular file, not a link to AGENTS.md"); `_text_lines()` in `engine.py`; the lint test uses `_lint`.
- `take_over_into` goes through `_with(takeover_block=...)`.
- Comments made one line (`obj.py`, `core.py`, `engine.py`); `bakefile.py`'s glossary comment was already one line.
- Load errors: a plain exception from the bakebook prints `<Type>: <message>` and "Run with -v for the traceback." at default verbosity; the Rich traceback shows at `-v` and higher.
- `domain.md` File structure no longer shows a root `GLOSSARY.md`; it points to `GLOSSARY-MAP.md` for each glossary's path.

### Operator decisions (factory-decisions)

- Live 2: restoring a hand-edited Shared glossary is `bake mc sync --force` (or `git restore`); no engine change. The lint error already names `bake mc sync --force` (checked on a scratch Factory repo). Criterion reworded and ticked; spec story 43 matches.
- Term wording approved by the operator; criterion ticked.
- bakefile drops its `_get_glossary_topics()` override, so its Shared glossary carries the default Space and Managed file wording.
- `docs/reference/GLOSSARY.md`: the second `## Git hooks` section (after `## Factories`) is deleted; the first is kept.
- The takeover engine changes are now Factory-only: `take_over_into(block)` is replaced by `ManagedFile.take_over_hand_file(into=None)`, which every Factory template sets (see ticket 02 Comments, ADR 0024).
