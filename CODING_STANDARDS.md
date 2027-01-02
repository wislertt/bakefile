<!-- managed by bakefile; run `bake mc view <path>` to see what you may edit -->

# CODING_STANDARDS.md

Mechanical rules live in the automated checks (`bake lint --all-tiers`). This file holds the judgement calls.

## Docstrings

- Multi-line docstrings use NumPy format.

## Design principles

- Review every change under `src/` against Library scope and Dry run, and every change against Wrapped tools, all in `docs/reference/design-principles.md`.

## Migrations

- Check that a Migration's `apply` edits no file `bake.lock` lists and renames nothing onto an existing or already-claimed target, as the contract under "Migrations" in `docs/site/bakelib/spaces.mdx` says.

## Startup

- Mark hand-written laziness for startup (an import moved into a function, a module `__getattr__`, a lazy export table) with `# pre-3.15-lazy`. PEP 810 lazy imports make it redundant on 3.15+.

## Naming

- A reusable Bakebook's class name ends in its kind: `Space`, `Utils`, `Vars`, `EnvBakebook`, or `Factory` for a Space that sets up part of a Factory. Any other ends in `Bakebook`. A base that is not a Bakebook ends in `Mixin` when it only sets values, or `Hook` when it only holds a shared hook's default (`docs/adr/0010-four-kinds-of-reusable-bakebook.md`).
- The `Base` prefix marks a class that does not work until the user adds to it, such as `BaseSpace`. A class complete as it is has no `Base`, even when others build on it.

## Shared hooks

- A hook that two Spaces define takes its default from a base both share, as `SubDeployUnitsHook` does, with a test in both base orders. Otherwise the Space listed first in a bakebook's bases can hide the other's override. Principle 6 in `src/bakelib/spaces/README.md` says which base.

## Tool output

- Read a tool's output in its machine form (`-z`, `--json`), and pass `env=PLAIN_OUTPUT_ENV` (from `bake`) to `ctx.run` for a tool that colours a captured output when `FORCE_COLOR` or `CLICOLOR_FORCE` is inherited, as `gh` does. Parsing the text of `git clean -n` once deleted a tracked file.

## Type checking

- A `# ty: ignore` in `src/` needs a reason ty cannot see. An `incompatible-method-override`, or a `missing-attribute` on a `super()` call, usually means the class tree is wrong: an override that adds a required parameter, or a mixin calling a method its bases lack. Fix the design first.

## Coverage

- A `codecov/patch` failure means a missing unit test: add one, and do not add coverage to integration or e2e tests.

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
