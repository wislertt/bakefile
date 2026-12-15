# 01: Roll-up of sub-Bakebook summaries at the root

Status: resolved

**Blocked by:** None (can start immediately)

**What to build:** after `bake foreach <cmd>`, the root's run summary lists, under each SubBakebook's path and in declared order, what that SubBakebook's own run summary held: the failed and warned steps of its stepped commands (for example `services/billing: lint 1 failed (ty)`) and its success, info, warning and error entries. A SubBakebook no longer prints its run summary at the end of its own output. See the spec's Solution and Implementation Decisions.

- [x] Each SubBakebook's task gets its own `_BAKE_RUN_SUMMARY_FILE`, set by hand since bake strips internal variables, in a temporary folder that lives for the run.
- [x] After the runner, each SubBakebook's file is absorbed into the root's run summary under its path, in task order; this happens when the runner fails or is interrupted too, before the failure is raised.
- [x] Step results print as a tally naming the path and the failed and warned steps; a SubBakebook with only passed steps and no entries prints nothing.
- [x] In GitHub Actions, each gathered warning and error is its own annotation naming its SubBakebook.
- [x] The root's exit code, result rows and one-line count are unchanged.
- [x] Works with `-c 1`, `-v`, `--include`/`--exclude`, a Foreach command's own `sub_bakebooks`, and under a dry run.
- [ ] Prefactor if it helps: the temp-file, absorb and failed-outside-a-step logic `bake update` uses for `post-update` becomes one helper both callers share, with `bake update`'s behaviour unchanged. Not done: `bake update` stays as it was, and the failed-outside-a-step half belongs to ticket 02.
- [x] The MetaBakebook docs' run summary paragraph, which says the root does not gather SubBakebook summaries, describes the roll-up instead.
- [x] Integration tests on a real `bake foreach` run, with a SubBakebook whose stepped command has one failing and one warning step: failed and warned steps under the path; a warning from a passing SubBakebook; declared order; no summary left at the end of a SubBakebook's own output; exit code and count unchanged; `-c 1`; `--include`. Tests assert on printed output and exit codes, not on the file.
- [x] If the run summary's grouping changes, run summary unit tests cover the layout and the annotation.
