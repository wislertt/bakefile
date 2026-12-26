# Ticket tracker slot: `LocalMarkdownTrackerFactory`

Part of the Factory design (`src/bakelib/factories/README.md`): the files the ticket tracker variant manages and what it fills in base files.

The one variant bakelib has. Tickets are markdown files committed in the repo.

## `docs/agents/issue-tracker.md`

- **Why managed:** every repo with this tracker shares one `.tracker/` layout, so skills and agents find specs and tickets in the same place.
- **Audience:** agents.
- **Load:** pointed.
- **Guarded by:** the `tracker-layout` lint step, which is the rule. The file's prose only helps an agent pass it the first time.

| Part                        | Owner                         | Kind      | Filled by                                       |
| --------------------------- | ----------------------------- | --------- | ----------------------------------------------- |
| Title and opening paragraph | `LocalMarkdownTrackerFactory` | patterned | hook `intro`, from `_get_issue_tracker_intro()` |
| Layout and conventions      | `LocalMarkdownTrackerFactory` | fixed     | template                                        |

## `docs/agents/triage-labels.md`

- **Why managed:** the triage skills expect one label for each role, the same in every repo with this tracker.
- **Audience:** agents.
- **Load:** pointed.

| Part       | Owner                         | Kind  | Filled by |
| ---------- | ----------------------------- | ----- | --------- |
| Whole file | `LocalMarkdownTrackerFactory` | fixed | template  |

## `.tracker/backlog/.gitkeep`

- **Why managed:** git keeps no empty folder, and the folder can start empty. The template is the one `docs/adr/.gitkeep` uses.
- **Audience:** nobody reads it: it only puts the folder in git.
- **Load:** none.

| Part       | Owner                         | Kind  | Filled by                           |
| ---------- | ----------------------------- | ----- | ----------------------------------- |
| Whole file | `LocalMarkdownTrackerFactory` | fixed | template `gitkeep`, the header only |

## `.tracker/active/.gitkeep`

- **Why managed:** as for `.tracker/backlog/.gitkeep`.
- **Audience:** nobody reads it: it only puts the folder in git.
- **Load:** none.

| Part       | Owner                         | Kind  | Filled by                           |
| ---------- | ----------------------------- | ----- | ----------------------------------- |
| Whole file | `LocalMarkdownTrackerFactory` | fixed | template `gitkeep`, the header only |

## `.tracker/archive/.gitkeep`

- **Why managed:** as for `.tracker/backlog/.gitkeep`.
- **Audience:** nobody reads it: it only puts the folder in git.
- **Load:** none.

| Part       | Owner                         | Kind  | Filled by                           |
| ---------- | ----------------------------- | ----- | ----------------------------------- |
| Whole file | `LocalMarkdownTrackerFactory` | fixed | template `gitkeep`, the header only |

## `.tracker/state/retro/.gitkeep`

- **Why managed:** as for `.tracker/backlog/.gitkeep`.
- **Audience:** nobody reads it: it only puts the folder in git.
- **Load:** none.

| Part       | Owner                         | Kind  | Filled by                           |
| ---------- | ----------------------------- | ----- | ----------------------------------- |
| Whole file | `LocalMarkdownTrackerFactory` | fixed | template `gitkeep`, the header only |

## What it fills in base files

| File                      | Part                                                             |
| ------------------------- | ---------------------------------------------------------------- |
| `AGENTS.md`               | Agent skills: Issue tracker, Triage labels                       |
| `docs/agents/steering.md` | The Last retro to Speed steps of a retro, the tracker's map rows |
| `docs/agents/debrief.md`  | Where debriefs go                                                |
| `CONTRIBUTING.md`         | Tickets: where work is tracked                                   |

## Folders the tracker does not manage

bake writes no file here but the `.gitkeep`. The layout is fixed by `docs/agents/issue-tracker.md` and checked by the `tracker-layout` lint step.

| Path                    | Holds                                                                                                     |
| ----------------------- | --------------------------------------------------------------------------------------------------------- |
| `.tracker/backlog/`     | Work that is not a spec yet                                                                               |
| `.tracker/active/`      | One folder per spec in progress: the spec, tickets, research, debriefs                                    |
| `.tracker/archive/`     | Completed specs, waiting for the retro that reads and deletes them                                        |
| `.tracker/state/retro/` | Watches: findings seen too few times to route or declined by the maintainer, kept by a retro's Watch step |

Nothing here is lasting knowledge. A retro moves what should last to its home in "Which home for which content" (`src/bakelib/factories/_docs/base-factory.md`).

bake writes a `.gitkeep` in each of these four folders, as it does for `docs/adr/`.

A retro also keeps three files of its own in `.tracker/state/`: `retro-last.md`, `retro-fixes.md` and `retro-scorecard.md`. The Last retro step (`src/bakelib/factories/tracker/retro-read-steps.md`) says what each holds.
