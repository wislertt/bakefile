<!-- managed by bakefile; run `bake mc view <path>` to see what you may edit -->

# Shared glossary

The terms this repo shares with other repos, written by bake from this repo's Factory. Do not edit or add terms here: `bake mc sync` reverts any change. Add new terms to this repo's own glossary, listed in `GLOSSARY-MAP.md`.

## Bakefile

The words for this repo's `bakefile.py` and the files bake manages. The rest of bakefile's vocabulary is on its docs site, https://bakefile.wisl.dev.

**Bakebook**:
A class that holds commands and variables, so tasks can be composed, inherited and reused. A `bakefile.py` exposes one.
_Avoid_: recipe, task class, bake book

**Space**:
A reusable Bakebook for one concern or project type, such as a Python library or the Factory, which a repo's Bakebook builds on to get its commands and files.
_Avoid_: recipe, template, plugin

**Managed file**:
A file bake writes from a template, the same in every repo that uses it; the repo edits only its editable blocks, and bake reverts any other edit.
_Avoid_: generated file, template file

**Editable block**:
A marked part of a managed file whose content the repo owns, kept across template upgrades.
_Avoid_: hole, editable (as a noun), region

**Managed block**:
A part of a managed file that bake writes, from the template's own text or through a template hook; bake reverts a hand edit to it.

**Factory**:
The automated pipeline that turns tickets into merged pull requests through agent runs with no human driving, built from swappable parts such as the ticket tracker, git host, runner and orchestrator.
_Avoid_: software factory (in names), agent pipeline, orchestrator (one part of a factory)

**Factory slot**:
One swappable part of a Factory, filled by a variant listed in the bakebook's bases. bakelib has one, the ticket tracker, which takes exactly one variant.
_Avoid_: plugin, adapter, component, provider, service

**Ticket tracker**:
Where tickets live, and the factory's human interface: humans schedule work by filing tickets and talk to agents in their comments.

**Steering file**:
A file that directs an agent's work in a repo, loaded into every context or reached through a pointer.
_Avoid_: context file, instructions file

**Steering map**:
The table listing each Steering file, when it loads, which task reads it, and which findings mean editing it.

**Debrief**:
Facts a run records for a later retro, committed with its work.
_Avoid_: retro notes, session log, learnings
