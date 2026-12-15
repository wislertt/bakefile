# `bake foreach` gathers each SubBakebook's run summary at the root, and skips SubBakebooks without the Env

Status: ready-for-agent

Promoted from the backlog item `task-runner-comparison-ideas` in a grilling session on 2026-12-15. That session also settled the scope of MetaBakebook in [ADR 0027](../../../docs/adr/0027-metabakebook-runs-one-declared-command-once-per-sub-bakebook.md): one declared Foreach command, run once per SubBakebook, with no graph and no per-env fan-out. This spec stays inside that scope.

## Problem Statement

A user who runs `bake foreach lint` across many SubBakebooks gets one result row per SubBakebook and a one-line count at the end ("2 passed, 1 failed in 2.4s"). What failed inside each SubBakebook (which lint step, which warning) is only in that SubBakebook's own run summary, printed as the last part of its output. With 30 SubBakebooks the user scrolls through each failed SubBakebook's output to find out what failed. Warnings from passing SubBakebooks are worse: their output is hidden unless `-v` is given, so a warning there is never seen at all.

The same user who wants every SubBakebook to run in one env (deploy everything to `p`) has nothing in `bake foreach --help` or the MetaBakebook docs that says how. It works through the inherited environment, but only someone who read the code knows that, and knows that a SubBakebook entry's own `env` beats it.

When the Env exists in only some SubBakebooks (`d1` in some, only `d`, `n`, `p` in others), `ENV=d1 bake foreach deploy` is worse than unclear. Each SubBakebook without `d1` fails while loading its `bakefile.py`, but the ones that have it, started in parallel, deploy anyway. The user gets a partial deploy and a red run, and has to know which SubBakebooks to `--include` to avoid it.

The entry field `env` also clashes with the glossary: **Env** means a deployment environment, but `SubBakebook.env` holds environment variables.

## Solution

At the end of a `bake foreach` run, the root's run summary lists, under each SubBakebook's path, what that SubBakebook's own run summary held: the failed and warned steps of its stepped commands (for example `services/billing: lint 1 failed (ty)`) and its warnings and errors. A SubBakebook no longer prints its run summary at the end of its own output; the root prints it once, gathered, where the user already looks.

A SubBakebook entry can declare the Envs it offers: `SubBakebook("services/b", envs=["d", "n", "p"])`. When the MetaBakebook's Env variable (`ENV` by default) is set, `bake foreach` skips a SubBakebook that does not offer that Env, showing `skipped (no Env d1)` on its row, and runs the rest. An entry with no `envs` runs for every Env, as today. A run in which no SubBakebook offers the Env fails, so a typo never reads as green. The environment-variable field `env` becomes `env_vars`; `env` keeps working as a deprecated alias.

`bake foreach --help` and the MetaBakebook docs show how to pick one Env for every SubBakebook (`ENV=p bake foreach deploy`), how declared `envs` skip SubBakebooks without it, how to run several Envs (a shell loop over runs), and that a SubBakebook entry's `env_vars` wins over the inherited value.

## User Stories

1. As a monorepo maintainer, I want the root summary of `bake foreach lint` to name each SubBakebook's failed steps under its path, so that I know what to fix without reading each SubBakebook's output.
2. As a monorepo maintainer, I want a SubBakebook's warned steps in the root summary, so that a warning in a passing SubBakebook is not hidden by the folded output.
3. As a monorepo maintainer, I want the warnings and errors a SubBakebook's command wrote to its run summary to appear at the root under its path, so that messages like "lock is stale" from one SubBakebook are not lost among thirty.
4. As a monorepo maintainer, I want info and success entries from a SubBakebook gathered too, so that the root summary is the whole of what each SubBakebook reported.
5. As a monorepo maintainer, I want each SubBakebook's entries grouped under its path, in the order the SubBakebooks are declared, so that I can scan the summary the same way I scan the result rows.
6. As a monorepo maintainer, I want a SubBakebook that reported nothing to add nothing to the root summary, so that a clean run of thirty SubBakebooks stays short.
7. As a monorepo maintainer, I want a SubBakebook's run summary printed only once, at the root, so that the same failure does not appear twice.
8. As a monorepo maintainer, I want the root summary gathered when a SubBakebook fails, so that the run that most needs it has it.
9. As a monorepo maintainer, I want the root summary gathered for the SubBakebooks that finished when I press Ctrl-C, so that an interrupted run still shows what it learned.
10. As a monorepo maintainer, I want the root's exit code unchanged by the roll-up, so that CI keeps failing exactly when it failed before.
11. As a monorepo maintainer, I want the root's one-line count ("2 passed, 1 failed") unchanged, so that the roll-up adds detail and changes no result.
12. As a monorepo maintainer, I want a SubBakebook that fails outside any step (a crash, a missing command) to show at the root as failed even with no step results, so that the roll-up never reads as a pass for it.
13. As a monorepo maintainer, I want a SubBakebook that writes no summary file (an older bake pinned in its inline metadata, or one that died first) to keep printing its own summary in its output, so that nothing it reported is lost.
14. As a monorepo maintainer, I want such a SubBakebook to add no error of its own to the root summary, so that pinning an older bake in one SubBakebook does not make every run look broken.
15. As a monorepo maintainer, I want the roll-up to work with `-c 1`, so that a streamed run ends with the same gathered summary as a parallel one.
16. As a monorepo maintainer, I want the roll-up to work with `-v`, so that showing every output does not change what the summary holds.
17. As a monorepo maintainer, I want the roll-up to work under a dry run, so that `bake -n foreach update` gathers what each SubBakebook's dry run reported.
18. As a monorepo maintainer, I want `--include`, `--exclude` and a Foreach command's own `sub_bakebooks` respected, so that only SubBakebooks that ran appear in the roll-up.
19. As a CI user, I want each gathered warning and error to come out as its own GitHub Actions annotation naming its SubBakebook, so that the annotation says where the problem is.
20. As a Space author whose step calls `self._foreach(...)`, I want the SubBakebooks' warnings and errors to reach the run summary under their paths, so that a foreach inside a step does not hide them.
21. As a Space author whose step calls `self._foreach(...)`, I want no extra tally line for that foreach, so that the step's row stays the one result for it, as the one-line count already does.
22. As a Space author, I want a nested hand-over to keep working, so that a foreach inside a command that is itself handing its summary to a parent bake passes the gathered entries on.
23. As a monorepo maintainer, I want `bake foreach --help` to say how to run every SubBakebook in one env, so that I can find `ENV=p bake foreach deploy` without reading the code.
24. As a monorepo maintainer, I want the MetaBakebook docs to show a shell loop for running several envs, so that I can replace a removed `bd` command locally.
25. As a monorepo maintainer, I want the docs to say that a SubBakebook entry's `env` wins over the inherited value, so that a pinned entry does not surprise me during a run for another env.
26. As a monorepo maintainer, I want the docs to point to ADR 0027 for why per-env fan-out and a graph between SubBakebooks are not offered, so that I do not file a request the project has already declined.
27. As a reader of the MetaBakebook docs, I want the run summary section to describe the roll-up, so that the docs no longer say the root does not gather SubBakebook summaries.
28. As a monorepo maintainer, I want to declare on a SubBakebook entry which Envs it offers, so that `bake foreach` knows without loading each SubBakebook.
29. As a monorepo maintainer, I want `ENV=d1 bake foreach deploy` to skip the SubBakebooks that do not offer `d1`, so that an Env only some SubBakebooks have deploys where it exists and fails nowhere.
30. As a monorepo maintainer, I want a SubBakebook skipped for its Env never to start, so that no deploy half-runs in a SubBakebook that cannot load that Env.
31. As a monorepo maintainer, I want a skipped SubBakebook's row to say `skipped (no Env d1)`, so that I can tell it from one never started because of `--fail-fast`.
32. As a monorepo maintainer, I want SubBakebooks skipped for their Env counted as skipped and leaving the exit code alone, so that a run that did everything it could is green.
33. As a monorepo maintainer, I want a run in which no selected SubBakebook offers the Env to fail and list the Envs that are declared, so that `ENV=dl` (a typo) never passes with everything skipped.
34. As a monorepo maintainer, I want an entry with no `envs` to run for every Env, so that SubBakebooks with no Envs (libraries, tooling) keep running as today.
35. As a monorepo maintainer, I want every SubBakebook to run when the Env variable is unset, so that `bake foreach lint` is unchanged and each SubBakebook picks its own default Env.
36. As a monorepo maintainer whose SubBakebooks read `STAGE` instead of `ENV`, I want to set the Env variable's name once on the MetaBakebook, so that the filter reads the variable my SubBakebooks read.
37. As a monorepo maintainer, I want an entry that both declares `envs` and pins the Env variable in `env_vars` to fail at load, so that a contradictory entry is caught before any run.
38. As a monorepo maintainer, I want an entry's `envs` to apply to every SubBakebook its glob matches, so that `services/*` with one list covers all services.
39. As a monorepo maintainer, I want the environment-variable field named `env_vars`, so that "Env" means a deployment Env everywhere, as the glossary says.
40. As a monorepo maintainer with existing bakefiles, I want `env` to keep working as a deprecated alias of `env_vars`, so that upgrading bakefile does not break my root bakefile.
41. As a monorepo maintainer, I want `--include`, `--exclude` and a Foreach command's own `sub_bakebooks` applied before the Env filter, so that the "no SubBakebook offers the Env" error counts only the SubBakebooks I selected.

## Implementation Decisions

- **Reuse the existing hand-over.** bake already has one: a bake process that finds the internal `_BAKE_RUN_SUMMARY_FILE` variable writes its summary entries and the step results of its tallies to that file instead of printing them, and the parent absorbs the file into its own summary. `bake update` uses it for `post-update`. The file format already carries step results (passed, warned, failed with exit codes, skipped, not run, interrupted), so no format change is needed.
- **One summary file per SubBakebook per run.** MetaBakebook sets `_BAKE_RUN_SUMMARY_FILE` in each SubBakebook's task env, pointing at a file of its own in a temporary folder that lives for the run. It must be set by hand, as `post-update` does: bake strips internal variables from every command it starts.
- **Absorb after the runner, in declared order.** After the runner ends, MetaBakebook reads each SubBakebook's file in the order of the tasks it ran and adds what it finds to the root's run summary under that SubBakebook's path. This must happen when the runner fails or is interrupted too, before the failure is raised.
- **Grouping under the path.** Each SubBakebook's entries print together under its path. Its step results are worded as a tally naming the path and the failed and warned steps, like the tally the SubBakebook would have printed itself (for example `services/billing: lint 1 failed (ty)`). A SubBakebook whose step results all passed with no entries prints nothing. The exact layout follows the run summary's existing look for entries nested under a tally; the implementer picks between extending `under` to name a SubBakebook and a prefix on the message, whichever keeps the GitHub Actions annotation naming the SubBakebook.
- **A SubBakebook that failed with no failed step** gets an error entry naming its path and exit code, as `post-update` does when it fails outside a step, so the roll-up never reads as a pass.
- **A missing or unreadable file** means the SubBakebook printed its own summary (an older bake ignores the variable) or died first. The root adds nothing for it, and its result row and output already show what happened.
- **Inside a step** (when `current_step()` is set), the roll-up adds the SubBakebooks' entries and the failed-outside-a-step errors, but no tally line for the step results: the step's row is the result, as the one-line count is already hidden there.
- **Nested hand-over** needs no special case: a root that is itself handing over writes the absorbed entries on to its own parent like any other entries.
- **Declared Envs on an entry.** `SubBakebook` gains `envs`: the Envs its SubBakebooks offer, or none declared (the default), meaning every Env. MetaBakebook gains `env_var_name`, default `"ENV"`, matching `EnvBakebooks.get(env_var_name=...)`, read from the root's environment for every SubBakebook.
- **The Env filter.** When the Env variable is set and non-empty, a SubBakebook whose entry declares `envs` without that Env is skipped: never started, shown with `skipped (no Env <env>)` on its row, counted as skipped, and not failing the run. The filter runs after `--include`, `--exclude` and a Foreach command's own `sub_bakebooks`. When every selected SubBakebook is skipped by it, the run fails before starting any, naming the Env and listing the declared Envs. An unset or empty Env variable skips nothing.
- **A wrong declaration is accepted.** If the root lists an Env a SubBakebook lacks, that SubBakebook fails at load as today. If a SubBakebook offers an Env the root does not list, it is skipped with its reason on the row. No check loads SubBakebooks to compare (ADR 0027).
- **Contradictory entry.** An entry that declares `envs` and also sets the Env variable in `env_vars` fails at load.
- **Rename `env` to `env_vars`.** `SubBakebook.env` becomes `env_vars`; `env` stays as a deprecated alias that warns once, following the repo's existing deprecation conventions. Two entries reaching the same SubBakebook compare both `env_vars` and `envs` (see ticket 04's duplicate rule).
- **Docs and help (no new option).** `bake foreach --help` gets a line on picking one Env for every SubBakebook through the inherited environment. The MetaBakebook docs get a short section: `ENV=p bake foreach deploy`; declared `envs` and the skip; a shell loop for several Envs; a SubBakebook entry's `env_vars` wins over the inherited value and a SubBakebook's `.env` file does not; per-env fan-out and a graph between SubBakebooks are out by ADR 0027. The run summary paragraph that says the root does not gather SubBakebook summaries is rewritten to describe the roll-up.
- **`bake/bakebook/README.md`** names `bake update` as the user of the hand-over; add `bake foreach` there.

## Testing Decisions

- Test what the user sees at the root: the root's printed summary, the SubBakebook output shown under a row, and the exit code. Do not assert on the temporary file, its path or its JSON.
- **Main seam: a real `bake foreach` run** in the MetaBakebook integration tests. Their fixture already has SubBakebooks whose commands write summary entries and fail. Add a SubBakebook with a stepped command that has one failing and one warning step. Cover: failed and warned steps under the path; a warning from a passing SubBakebook; entries grouped per SubBakebook in declared order; no summary left at the end of a SubBakebook's own output; the exit code and one-line count unchanged; `-c 1`; `--include`.
- **Unit tests with the existing `FakeRunner`** in the MetaBakebook unit tests, for what a real run cannot cheaply produce: each SubBakebook's task gets its own summary file variable; a SubBakebook with no file adds nothing; a SubBakebook that failed with no failed step adds the error entry; inside a step no tally line is added; entries are absorbed when the runner raises.
- **The Env filter** is tested in the MetaBakebook unit tests with `FakeRunner` (which SubBakebooks start, the skipped rows, the all-skipped error, unset Env, `env_var_name`, the contradictory entry, the `env` alias), plus one integration case with real `EnvBakebooks` SubBakebooks where one lacks the Env: it is skipped and the others run.
- If the summary's grouping logic changes (for example `under` learning to name a SubBakebook), add cases to the existing run summary unit tests for the layout and for the GitHub Actions annotation.
- Prior art: the `post-update` hand-over tests for `bake update`, and the `remark` and `boom` commands in the MetaBakebook integration fixture.
- Run only the targeted tests during work; follow `tests/README.md` for which suite a test goes in.

## Out of Scope

- Per-env fan-out of one SubBakebook (named variants, a `runs` callable on `ForeachCommand`) and any dependency graph between SubBakebooks: declined by ADR 0027.
- A `bake foreach --env KEY=VALUE` option: declined for now (ADR 0027); revisit if a Windows user or a pinned-entry precedence problem shows up.
- A `bake foreach --any <cmd>` escape hatch: declined by ADR 0027.
- Asking a SubBakebook which Envs it offers, or checking the root's `envs` against it: declined by ADR 0027.
- Changing the result rows, the one-line count or the live display, apart from the `skipped (no Env …)` reason on a row.
- Positioning bakefile against Projen and other tools: dropped while managed content is in beta.

## Further Notes

- **Ideas dropped for lack of evidence**, from the same backlog item. Revisit each only if the evidence shows up:
    - _Dynamic concurrency budget_ (a jobserver-style token pool instead of the budget split once up front): revisit if a monorepo with uneven SubBakebook runtimes shows idle cores.
    - _Per-SubBakebook startup cost_: revisit if a run with 30+ SubBakebooks measures the per-process startup as a real share of its time.
    - _Checking declared `envs` against each SubBakebook_: revisit if an Env added to a SubBakebook but not to the root goes unnoticed in a real repo.
    - _`ForeachCommand(missing="skip")`_: revisit if a repo needs to run a command in SubBakebooks that lack it and a Foreach command's own `sub_bakebooks` cannot express which ones. Note that "no such command" is a plain Click usage error (exit 2), not a code of its own, so it cannot be told apart from other usage errors today.
- **Ticket 04, apart from the roll-up:** a path listed twice in `sub_bakebooks` becomes a load-time error instead of being silently cut to one run. Overlapping globs still merge when their `env` is the same, and different envs for the same SubBakebook are an error. This replaces the unit test that asserts a SubBakebook declared twice runs once.
