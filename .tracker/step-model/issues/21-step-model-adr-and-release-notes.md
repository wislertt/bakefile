# 21: Step model ADR and release notes

Spec: [step model](../spec.md).

**What to build:** A reader of the repo finds why the step model is shaped this way, and a downstream repo owner finds every breaking change with a before and after.

**Blocked by:** 17, 18, 19, 20

**Status:** resolved

- [x] One ADR records: priorities over named edges, steps alone by default, tier separate from priority, and why the hooks return a named `Steps` collection with verbs where ADR 0011 chose a list.
- [x] Release notes cover every breaking change with a before and after: the hooks' return type and the three verbs, the removed setup-dev and update override points, the removed fixed-spot hooks, foreach's `--keep-going`, `rustup` leaving `update -ff`, `managed-content-sync` moving to `PRE`, the group headers going away.
- [x] The docs site covers the stepped commands as a whole: "prefer a priority, use `after=` or `before=` only between two steps of one priority", that a Space does not name a sibling Space's step, and that an alone step between two parallel ones splits their batch.
- [x] `GLOSSARY.md` holds every term settled in Lock terms, Built-in step audit and Run summary, and no entry still names a fixed-point step.
- [x] `bake lint --slow` and `bake test` pass.

## Comments

- The ADR is `docs/adr/0013-stepped-commands-order-by-checkpoints.md`. ADRs 0008 and 0012 still described the old shape: 0008 has an amendment paragraph (the three Migration steps, exit 1 in place of exit 2, lint keeping going), and 0012 names the stages where it said "fixed-point steps".
- The repo had no release notes and no changelog; earlier breaking changes were written inline on the page of the feature ("Before this release" in `docs/site/bakelib/managed-content.mdx`). The notes are a new docs site page, `docs/site/release-notes/step-model.mdx`, in a new "Release notes" group of `docs.json`. The page is named for its subject, since the release ships as the next patch and its number is not known yet; it says "the release after 0.0.94".
- The "before" examples are written against 0.0.94, where lint was extended through `_lint_fast()` and `_lint_slow()`. Those two are removed as well and are not in this ticket's list, so the notes add them. The dict-returning step hooks and the four fixed-spot hooks never reached a release (they came with adopt-bakelib-next), so their sections say they concern code written against an unreleased bakelib, such as a staging package.
- The shared model is a new page, `docs/site/bakelib/stepped-commands.mdx`: the step's fields, tier against priority, how a run is ordered, the three verbs, placing a step and the common flags. The three guidance points of this ticket were already in "Lint steps" of `spaces.mdx` as single sentences; the new page gives each its own part with an example. The per-command tables stay in `spaces.mdx`, which links to it.
- Run for real while writing: every `--plan` output on the two pages, the three `Steps` error messages, and the batch split (three one-second steps took 3.3s with the alone step between the two parallel ones and 2.2s with it at `FORMAT`), in throwaway projects under `/tmp` whose steps only `echo` or `sleep`. The "after" examples of the release notes were loaded and planned the same way. The terminal rows (`✓ name  time`) are written from the log form of those runs, since no terminal was attached.
- `GLOSSARY.md` is unchanged: every term settled in Lock terms, Built-in step audit and Run summary was already there in the settled wording, and the Fixed-point step entry is gone. The words "fixed-point step" remain once, in the `_Avoid_` line of Stage, which is Lock terms' own wording. "Anchor step" and "tally" are used across the docs and have no entry: no ticket settled them as glossary terms.
- Wording chosen where the spec and the code differ:
    - The spec says an alone step splitting a batch is "visible in `--plan`". `--plan` has no column for `parallel` or for batches, so the docs say `parallel` never changes the order `--plan` prints and show the split by its running time.
    - The spec says an interactive step is shown "with the terminal attached". The runner only keeps the step an open block; the terminal comes from the step's own `ctx.run(cmd, interactive=True)`. The docs say that.
    - The spec's `rustup` anchor reason and the built code agree, but in setup-dev `rustup` is a parallel tools step at `TOOLS`, not an anchor; the ADR lists `rustup` as an anchor in update only.
- Seen while documenting, not changed here:
    - An `--include` or `--exclude` name that matches no step ends in a full Python traceback (`ValueError` from `plan_steps`), not a short error line. A misspelled or duplicate name in a hook does the same.
    - `bake update` with every step passing prints the `post-update` command row between the parent's rows and the tally (`✓ bake --chdir <dir> post-update  1.7s`), so the two processes do not look quite like one command.
