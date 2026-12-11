# A step or context shared by two member commands

Type: grilling
Status: resolved
Blocked by: 05

## Question

When two member commands of a join both need the same step or the same context, does the join keep it once?

Raised by [Three real shapes on the prototype](05-three-real-shapes.md). Today a name in two member commands is an error ([Joining stepped commands](03-joining-stepped-commands.md), [A context that spans steps](04-context-that-spans-steps.md)), so the trials named them apart and the work runs twice:

- **A step**: a library's `build` and its crate `deploy` each need the version tool built before their version bump. Under `bd` the natural name `version-tool` clashes, so the trial called the second one `crate-version-tool`, and `bd --registry crates` builds the tool twice (`_shape_library.py`, books `bakebook` and `naive`).
- **A context**: a platform's `build` and `deploy` each write the version into `pyproject.toml`. Under `bd` they are the contexts `version` and `deploy-version`, so the file is written, restored and written again (`_shape_service.py`, book `platform`).

To decide:

- Does a join keep one step when both member commands give the same name and the same function? What counts as "the same" when the function is a `partial` over a parameter?
- Where does the kept step run: in the first member command's phase only?
- What does `--exclude NAME` mean for it, and what does `bake deploy` alone still do?
- Does a context of the same name in two member commands become one that spans from the first to the last, staying open across the steps between them? That changes what runs inside it (an image push, an upload).
- Or does the error stay, with the rename as the written rule?

The recommendation from the session that ran the trials: keep a same-named, same-function step once, and keep the error for contexts until a real case needs the wider span. A prototype on `prototype/stepped-commands` may follow the decision.

## Answer

Resolved on 2026-12-09 with the developer. No: a join keeps nothing once. A step name or a context name in two member commands stays an error, and the work that two member commands share is named apart and guards itself.

### Decisions

- **A step of the same name in two member commands stays an error**, also when both give the same function. Keeping one automatically was rejected as dangerous: a step would leave a member command's phases with no line written by anyone, "the same" is unclear for a `partial` or a lambda, and the kept step could run outside a context the dropped one sat in.
- **A context of the same name in two member commands stays an error.** Merging the two into one wider context was rejected: it would stay open over everything between the member commands (an image push, a token write, a phase a child adds there), and a wider span can break the "nest or stay apart" rule against another context. The saving is one restore and one write of a file.
- **The rename is the rule.** The two steps, or the two contexts, are named apart, each after what it serves (`version-tool` in `build` and `crate-version-tool` in `deploy`, `build-version` and `upload-version`), as the trials did.
- **Work that costs something twice guards itself.** The function remembers on `self` that it ran and returns at once the second time. This is the map's convention for a value ("a consumer run alone computes it itself when it is missing"), applied to work. Under `bd --registry crates` both rows show and the second passes in no time. `bake deploy --registry crates` alone builds the tool. `--include` and `--exclude` keep their meaning, per name.
- **The second row says so**, as a guideline the runner does not enforce: the function prints one line when it returns early ("already built in this run"). A passed row is folded, so the line shows when the row is opened.
- **One context over the whole joined command is written by hand.** A joined command is an ordinary `Steps`, so its body can `remove_context` the two and `add_context("version", ..., phases=("build:package", "deploy:sync"))`. The plan then shows one `open` and one `close` row.
- **Dropping one step by hand before the join is not promoted** (`self.deploy(v, r).remove("version-tool")`), and `remove` gains no tolerance for a name that is not there.
- **No prototype and no new term.** The trials already run the rename (`_shape_library.py`, books `bakebook` and `naive`, and `_shape_service.py`, book `platform`, on `prototype/stepped-commands`), and the guard is ordinary Python. `docs/reference/GLOSSARY.md` does not change, and both error messages keep their wording.

### What the spec must carry

- The rename rule and the guard, with the version tool as the example, next to the "values on `self`" convention.
- The hand-written form of one context over a whole joined command.
- The platform trial's two bumps are not the same work: `version` takes its value from git and `deploy-version` from the built image, over different phases. They stay two contexts.
- Not tried: the guard on the prototype, and the hand-written wide context.
