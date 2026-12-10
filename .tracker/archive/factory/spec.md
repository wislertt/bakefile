# Factory v1: steering files and the Shared glossary

Status: ready-for-agent

Seed: `.tracker/backlog/factory.md` and `.tracker/backlog/factory-shared-glossary.md`, deleted once this spec took them (read them with `git show c51248b1:<path>`; their sources and lessons are folded in here). Decisions: grilling sessions on 2026-12-07; [ADR 0023](../../../docs/adr/0023-shared-glossary-in-its-own-file.md). Prototype evidence: a replay of `a723b38` on `c51248b1` (throwaway local branch `worktree-agent-a43a9531168f5400e`, never merged).

Integration branch: `factory`. Each ticket branches from it and merges back; `factory` lands on `main` as one squash merge after the release gate.

## Problem Statement

The maintainer keeps the same agent steering files in several repos (bakefile, dotfiles, agent-home): the `docs/agents/` files that tell Matt Pocock's skills how the repo tracks tickets, which triage labels it uses and where its vocabulary lives, the Agent skills section of `AGENTS.md`, and the `.claude/CLAUDE.md` link to `AGENTS.md`. They are copied by hand, so they drift: the repos already differ from each other and from the skill that first wrote them, and re-running that skill would overwrite local edits. Terms every repo shares (what a Bakebook or a managed file is, what a Factory is) are redefined, or missing, in each repo's glossary.

When a bakebook fails to construct, bake hides the reason behind "Bakebook 'bakebook' not found", so a Factory that rejects its bases cannot tell the user why.

## Solution

A repo opts in by listing `BaseFactory` and one ticket tracker variant as bases of its bakebook. `bake mc sync` then writes and keeps current:

- `AGENTS.md`, whose repo-specific content sits in one editable block and whose closing Agent skills section bake writes.
- The `.claude/CLAUDE.md` link to `AGENTS.md`.
- `docs/agents/domain.md`, and the ticket tracker's `docs/agents/issue-tracker.md` and `docs/agents/triage-labels.md`.
- `GLOSSARY-MAP.md`, listing the Shared glossary and, in an editable block, the repo's own glossaries.
- `docs/reference/SHARED-GLOSSARY.md`, the Shared glossary: terms written from code, grouped by Glossary topic, which a repo adjusts in its `bakefile.py`.

`bake lint` reports drift in any of them and a broken `CLAUDE.md` link. bake shows why a bakebook failed to load. bakefile adopts the Factory itself before release; dotfiles and agent-home follow after.

## User Stories

### Loading

1. As a bake user, I want bake to print the error raised while constructing my bakebook, so that I can fix it without rerunning with `-vvv`.
2. As a bake user, I want a bakebook name that my `bakefile.py` truly does not define to still say "not found", so that the two failures stay distinct.
3. As a bake user, I want a failed load to exit non-zero, so that scripts and hooks stop.

### Composing a Factory

4. As a repo maintainer, I want to set up a Factory by listing `BaseFactory` and a ticket tracker variant as bases, so that it composes like any other Space.
5. As a repo maintainer, I want a bakebook with `BaseFactory` and no ticket tracker variant to fail at load naming the missing slot, so that I do not get a half-configured Factory.
6. As a repo maintainer, I want a bakebook with two ticket tracker variants to fail at load naming both, so that inheritance does not silently merge them.
7. As a repo maintainer, I want the slot check to work whatever order I list the bases in, so that base order is not a hidden rule.
8. As a repo maintainer, I want a subclass of a variant to fill the slot once, so that I can customize a variant without tripping the check.
9. As a repo maintainer, I want the slot errors shown at default verbosity, so that I see them on my first run.
10. As a repo maintainer, I want a Factory to work alongside my existing Spaces (such as a Python library Space), so that adopting it changes nothing else.
11. As a bake user who never lists a Factory, I want bake's startup time unchanged, so that the feature costs nothing until I use it.

### Steering files

12. As a repo maintainer, I want `bake mc sync` to write `docs/agents/issue-tracker.md`, `docs/agents/triage-labels.md` and `docs/agents/domain.md`, so that Matt's skills find the same instructions in every repo.
13. As a repo maintainer using the GitHub-on-request tracker, I want my repo's slug in the steering files, so that they name the repo GitHub issues go to instead of generic text.
14. As a repo maintainer, I want repo-specific lines in a steering file to sit in editable blocks, so that template upgrades keep them.
15. As a repo maintainer, I want `AGENTS.md` written with my own content in one editable `body` block above a bake-written Agent skills section, so that I keep full control of everything except the part every repo shares.
16. As a repo maintainer adopting the Factory on a repo that already has `AGENTS.md`, I want `mc sync --force` to keep my existing content in the `body` block, so that taking over loses nothing.
17. As a new repo maintainer, I want the `body` block to start with a short stub, so that a fresh repo gets a working `AGENTS.md`.
18. As a repo maintainer, I want the Agent skills section's Issue tracker and Triage labels paragraphs to come from my ticket tracker variant, so that switching variants rewrites them.
19. As a repo maintainer, I want the Domain docs paragraph to point to `GLOSSARY-MAP.md` and say the Shared glossary is managed, so that agents read both glossaries and add terms to mine.
20. As a repo maintainer, I want `bake mc sync` to create the `.claude/CLAUDE.md` link to `AGENTS.md`, so that Claude Code reads the same steering file as other agents.
21. As a repo maintainer, I want `bake lint` to fail when the `CLAUDE.md` link is missing, is a regular file or points elsewhere, naming `bake mc sync --force` as the fix, so that the link cannot drift unseen.
22. As a repo maintainer, I want a second `bake mc sync` to change nothing, so that syncing is safe to repeat.
23. As a repo maintainer, I want `bake lint` to report a hand edit to a managed part of a steering file, so that drift is caught before it spreads.

### Local markdown with GitHub Issues on request

24. As a repo maintainer who tracks tickets in local markdown, I want a local-markdown ticket tracker variant, so that my steering files describe `.tracker/` specs and tickets.
25. As a repo maintainer who tracks tickets locally but files GitHub Issues when asked, I want a variant that adds "GitHub Issues on `<repo>` only when I ask" and the `gh` commands, so that agents default to local tickets and know how to file on GitHub.
26. As a repo maintainer, I want that GitHub repo set as a bakefile value, so that each repo names its own.
27. As the bakefile maintainer, I want bakefile to adopt the local-markdown-with-GitHub variant, so that its steering files match how it works today.
    - Note (2026-12-10): stories 25 to 27 no longer hold. `LocalMarkdownWithGitHubTrackerFactory` and `github_issues_repo` were removed on 2026-12-08. See `.tracker/backlog/github-tracker-steering.md`.

### Shared glossary

28. As a repo maintainer, I want `bake mc sync` to write the Shared glossary, so that every repo carries the same definitions of shared terms.
29. As a repo maintainer, I want my own glossary left untouched by bake, so that I keep editing it freely and nothing about it goes into `bake.lock`.
30. As a repo maintainer, I want to keep my own glossary wherever I like, so that the Factory does not force a move.
31. As a repo maintainer, I want `GLOSSARY-MAP.md` to list the Shared glossary and, in an editable block, my own glossaries, so that agents and the domain-modeling skill find all of them.
32. As the agent-home maintainer, I want the map's editable block to keep entries pointing at glossaries in other repos, so that my existing map survives the takeover.
33. As an agent in a grilling session, I want the Shared glossary's header and its map entry to tell me to add terms to the repo's own glossary, so that I do not write into a file bake will revert.
34. As a repo maintainer, I want the Shared glossary grouped by Glossary topic, each a subheading, so that it reads like a normal glossary.
35. As a repo maintainer, I want every topic `BaseFactory` ships included by default, so that adopting the Factory needs no glossary configuration.
36. As a repo maintainer, I want to drop one shared term, so that a term my repo does not use is not shown.
37. As a repo maintainer, I want to replace one shared term's definition, so that I can sharpen it for my repo without forking the topic.
38. As a repo maintainer, I want to add a topic of my own in my `bakefile.py`, so that terms shared across my own repos come from one place.
39. As a repo maintainer, I want to drop a whole topic by overriding the topic list without calling `super()`, so that I need no extra API.
40. As a child Factory author, I want to add topics through `super()`, so that my Factory's terms ship with it.
41. As an agent in a downstream repo, I want a small Bakefile topic (Bakebook, Space, Managed file, Editable block) with a pointer to the bakefile docs site, so that I understand `bakefile.py` and why some files must not be hand-edited without the whole bakefile vocabulary.
42. As an agent in a downstream repo, I want a Factory topic (Factory, Factory slot, Ticket tracker) aligned with Matt's software-factory vocabulary, so that the words match the skills I use.
43. As a repo maintainer, I want `bake lint` to report a hand edit to the Shared glossary, and `bake mc sync --force` (or `git restore`) to restore it, so that shared definitions stay shared.
44. As the bakefile maintainer, I want bakefile's own glossary moved to `docs/reference/GLOSSARY.md` and its entries for shared terms removed, so that no term is defined twice.

### Release and rollout

45. As the maintainer, I want all of this to land on `main` as one squash merge after a release gate, so that users get one coherent release.
46. As the maintainer, I want dotfiles to try the Factory through a git dependency before release, so that the design is proven downstream first.
47. As the maintainer, I want rollout to dotfiles and agent-home left to tickets in those repos, so that each outward change waits for my go.

## Implementation Decisions

### Load errors

- Where bake resolves the bakebook name in the loaded module, an exception raised while constructing the bakebook is reported with its message at default verbosity and a non-zero exit. A missing name keeps the "not found" message.

### Factory core

- New top-level `bakelib.factories` package beside `spaces` and `bakebooks`, with one module for the core and one subpackage per slot (v1: ticket tracker). `BaseFactory`, `LocalMarkdownTrackerFactory` and `LocalMarkdownWithGitHubTrackerFactory` are exported from `bakelib` through the lazy export table (ADR 0022), so importing `bakelib` does not import the factory package.
- Port the Factory core and local-markdown variant from `a723b38` (the prototype confirmed the code applies unchanged). Conflicts are the lazy export table and list entries; two stale test lines need fixing (`pre-commit` moved to `PreCommitSpace`, `bake_manage_content` is a `ClassVar`).
- `BaseFactory` is a Space (ADR 0010). It runs the slot check in `__init__`, not `model_post_init` (pydantic wraps `model_post_init` per class, so a variant listed first skipped it). Required slots in v1: ticket tracker only.
- A variant declares its slot with a `factory_slot` class variable counted only from each class's own namespace, so a subclass of a variant fills the slot once.
- `BaseFactory` owns `AGENTS.md`, the `.claude/CLAUDE.md` link, `docs/agents/domain.md`, `GLOSSARY-MAP.md` and the Shared glossary. It declares the ticket tracker protocol: a variant must provide its `docs/agents/` files and its Issue tracker and Triage labels paragraphs for the Agent skills section. `BaseFactory` alone cannot be constructed (slot check), so its templates are rendered through a composed class in tests.
- `LocalMarkdownTrackerFactory` implements the protocol with `issue-tracker.md` and `triage-labels.md`. `LocalMarkdownWithGitHubTrackerFactory` subclasses it (single parent; multiple inheritance from two variants would count the slot twice and both would write `issue-tracker.md`) and adds a `github_issues_repo` bakefile value plus the GitHub-on-request text and `gh` commands.
- The repo slug is the GitHub variant's `github_issues_repo` bakefile value; the plain local markdown variant names no repo.
- Taking over hand files (marker lines optional, `--force` into a declared block) applies only to files a Factory manages (ADR 0024); every other Space keeps ADR 0009.
- Templates are rewritten from bakefile's current hand-written `docs/agents/*.md` and `AGENTS.md`, not from `a723b38`'s (the prototype showed those drop the `.tracker/.scratch/<effort>/` paragraph and the `.tracker/backlog/<slug>.md` rule). Repo-specific lines become editable blocks. Templates follow "Rules for templates" in the managed-content docs.

### `AGENTS.md` shape

- One managed file: the managed header, one editable `body` block (the project summary, Read before working, Working rules and any other repo sections, with a short default stub), then the bake-written Agent skills section with three subsections: Issue tracker and Triage labels from the variant, Domain docs from `BaseFactory`. The `body` text is stored in `bake.lock` (about 40 lines for bakefile; accepted).
- The `.claude/CLAUDE.md` link (relative `../AGENTS.md`) is made during managed sync. `bake lint` gets a fast check owned by `BaseFactory` that fails when it is missing, a regular file or a link to anything else, naming `bake mc sync --force`.

### Shared glossary

- Data types `GlossaryTerm` and `GlossaryTopic`, exported from `bakelib.factories` only, not top-level `bakelib` (maintainer decision, 2026-11-29). A topic has a name, an optional intro line and its terms; `with_term` replaces a term of the same name or appends, `without_term` removes one. Both return a new topic.
- `BaseFactory` exposes the topic list through an overridable hook (`_get_glossary_topics()`). The default returns the Bakefile and Factory topics. A child adds through `super()`; dropping a whole topic is an override without `super()`.
    - Note (2026-12-10): `BaseFactory._get_glossary_topics()` (`src/bakelib/factories/core.py`) now returns no topics by default. bakefile's own `bakefile.py` adds the Bakefile topic with the Factory terms. `src/bakelib/factories/README.md`, "Which terms ship", records the change.
- Topic contents in v1:
    - **Bakefile**: Bakebook, Space, Managed file, Editable block, with an intro pointing to the bakefile docs site for the rest.
    - **Factory**: Factory, Factory slot (Matt's slot list: ticket tracker, ticket source, git host, orchestrator, runner, observability platform; harness and model are not a slot), Ticket tracker. Factory task waits until a task is built.
    - Definitions follow the glossary format: one or two sentences, an `_Avoid_` line, no implementation details. Wording is reviewed in the ticket.
- Files: `docs/reference/SHARED-GLOSSARY.md` is fully managed (no editable block), its header saying to add terms to the repo's own glossary. `GLOSSARY-MAP.md` is managed: the Shared glossary entry with the same note, then an editable block for the repo's own contexts, defaulting to the root `GLOSSARY.md`. bake never reads or writes the repo's own glossary.
- `docs/agents/domain.md` is rewritten for this layout: read `GLOSSARY-MAP.md`, the Shared glossary is managed, new terms go to the repo's own glossary.
- No collision check between shared and repo terms in v1. The first build's multi-context rendering, per-context values and `TemplateSuite` multi-path support are not brought back.

### bakefile adoption

- bakefile's bakebook lists `BaseFactory` and `LocalMarkdownWithGitHubTrackerFactory`; `mc sync --force` takes over its steering files with only managed header lines added.
- bakefile's glossary moves to `docs/reference/GLOSSARY.md`, pointers in `AGENTS.md`, `CONTRIBUTING.md` and `docs/reference/architecture.md` follow, and its entries for terms now in the Shared glossary are removed.
- Docs: a Factories page on the docs site (and its navigation entry), the line on the Spaces page, the root `README.md` bakelib line.

## Testing Decisions

- Good tests drive public behavior and check what a user would see: files on disk, `bake.lock`, exit codes and messages. They do not reach into private methods or the rendering engine.
- **Main seam: a composed Factory bakebook driven through its CLI in a temp project**, the pattern in the existing managed-content Space tests (`CliRunner` invoking the bakebook's app with `mc sync`, then reading the project directory). It covers the slot check (missing, doubled, base order, variant subclass), every written file, the `CLAUDE.md` link and its lint check, editable `body` and map entries surviving a re-sync and a `--force` takeover, idempotent re-sync, drift reported by lint, the GitHub variant's text, and Shared glossary topics (default, `with_term`, `without_term`, child topic through `super()`, topic dropped by override).
- **Template suite**: every new template gets an expected file and block-name snapshot in the existing managed-content template suite, for exact wording.
- **bake CLI load**: the existing CLI tests that load a `bakefile.py` from a directory cover a bakebook whose constructor raises and a truly missing name.
- `test_init.py` lists the new `bakelib` exports; a lazy-import check keeps `bakelib.factories` unimported at startup.
- Each ticket also carries live checks with a real `bake` run (on bakefile itself, a scratch directory, or a temporary `bakebook2`), and a perf check against trunk: `bake bench-startup` help scenario fails above a 5% regression; a new lint check fails above 0.2 s added to `bake lint` on bakefile.
- Developers run targeted tests; the full `bake test` runs before commit and at the release gate.

## Out of Scope

- The factory runtime: tasks, triggers, runs, runners, orchestrator, sandcastle, workflows and labels.
- Every slot except ticket tracker, and `GitHubIssuesTrackerFactory` (GitHub as the default tracker).
- A harness-and-model slot (not a slot in Matt's model).
- Collision lint between shared and repo terms.
- Multi-context rendering of the Shared glossary, per-file bakefile values, `TemplateSuite` writing one template at several paths.
- Managing the repo's own glossary or `docs/adr/`.
- A seed-once managed file mode.
- Rollout to dotfiles and agent-home: `ready-for-human` tickets in those repos after release.
- Skills install (pstack and similar ship user-level skills and write nothing into repos).

## Further Notes

- Release gate, before `factory` lands on `main`: `bake test` green on `factory`; bakefile on the new bases with `bake mc sync` up to date and `bake lint` passing; dotfiles tried through a git dependency; an `/interrogate` pass over the branch diff.
- Matt's skills may rename `docs/agents/*` files upstream (they changed in 1.1 to 1.3); bake now owns them, so a rename needs a template change here.
- Terms settled in this design are recorded in `GLOSSARY.md`: **Shared glossary** (was Shared language), **Glossary topic**, **Factory slot** (Matt's slot list, "service" avoided), **Ticket tracker**.
