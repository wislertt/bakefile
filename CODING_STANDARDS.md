<!-- managed by bakefile; run `bake mc view <path>` to see what you may edit -->

# CODING_STANDARDS.md

Mechanical rules live in the automated checks (`bake lint --all-tiers`). This file holds the judgement calls.

## Docstrings

- Multi-line docstrings use NumPy format.

## Library scope

`src/` holds only general-purpose code. A piece may be opinionated, but any repo can opt into it as it is, and nothing in it names or assumes a specific project. A need specific to particular projects, teams or organisations belongs outside `src/`, in code that subclasses and overrides ours (`docs/site/concepts/sharing-tasks.mdx`). Every part that differs between downstream repos or stacks is a named seam, so extending bakefile never means copying its code or using a private name. A change that needs such a copy has found a missing seam. A managed template or its `.expected` file holds only text that fits any user's repo; a fact about this repo goes in this repo's editable blocks. Review every change under `src/` against these rules.

## Wrapped tools

- Do not reinvent what a wrapped tool already does: use the tool's own command by default, such as `uv sync --frozen` rather than bake tracking a lock hash (wislertt/bakefile#222).

## Migrations

- Check that a Migration's `apply` edits no file `bake.lock` lists and renames nothing onto an existing or already-claimed target, as the contract under "Migrations" in `docs/site/bakelib/spaces.mdx` says.

## Startup

- Mark hand-written laziness for startup (an import moved into a function, a module `__getattr__`, a lazy export table) with `# pre-3.15-lazy`. PEP 810 lazy imports make it redundant on 3.15+, and a startup test lists every marked place once `requires-python` reaches 3.15.

## Naming

- A reusable Bakebook's class name ends in its kind: `Space`, `Utils`, `Vars`, `EnvBakebook`, or `Factory` for a Space that sets up part of a Factory. Any other ends in `Bakebook`.
- The `Base` prefix marks a class that does not work until the user adds to it, such as `BaseSpace`. A class complete as it is has no `Base`, even when others build on it.

## Type checking

- A `# ty: ignore` in `src/` needs a reason ty cannot see. An `incompatible-method-override`, or a `missing-attribute` on a `super()` call, usually means the class tree is wrong: an override that adds a required parameter, or a mixin calling a method its bases lack. Fix the design first.

## Coverage

- Unit tests cover every line by design, and only they run under coverage and upload to Codecov. A `codecov/patch` failure means a missing unit test: add one, and do not add coverage to integration or e2e tests.

## Comments

- A comment is one line, and only for a non-obvious why.
- A review checks every comment the diff adds against `docs/agents/pstack/comment-sicko.md` and reports each one that fails.
- A constraint comment says `do not remove`, `do not change wording`, or `talk to X before changing`. Keep it only when its rule is about something we cannot change. Otherwise offer the cheapest type, runtime check, test, or CI lint that enforces the rule, and wait for approval. If approved, encode the rule, then delete the comment. If not, delete the comment and report the constraint as open.
- `TODO`, `WAITING` and `SOMEDAY` comments stay. They override `comment-sicko.md`. Each names the work concisely in the form `MARKER(fields): text`, with any date as `YYYY-MM-DD`.
- `TODO` may name an owner, a date or both: `TODO(owner, 2027-03-01): text`.
- `WAITING` must name a revisit date and should link what it waits on: `WAITING(2027-03-01): drop the flag once https://github.com/org/repo/pull/123 ships`.
- `SOMEDAY` carries no commitment and may name an owner: `SOMEDAY(owner): text`.

## Prose

- One name per thing. One idea per sentence. Name the mechanism or the number.
- A review checks the prose the diff adds (docs, commit messages, PR bodies, tickets) against `docs/agents/pstack/unslop.md` and reports each line that fails.
