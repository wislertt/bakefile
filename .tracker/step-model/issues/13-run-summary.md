# 13: Run summary

Spec: [step model](../spec.md). Decision detail: [Run summary](08-run-summary.md).

**What to build:** A command sets a message aside with a severity while it runs, and bake prints all of them together as the last output of the run, also when the command fails or is interrupted.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] `self.ctx.summary` has `success`, `info`, `warning` and `error`, each taking a message of one or many lines and a markup flag. Adding an entry prints nothing.
- [ ] Entries are append-only and belong to one bake invocation: nested and chained commands share them, and two invocations in one test do not.
- [ ] bake prints the entries once, to stderr, in the order added, after one blank line and with no heading, as the last output before exit: on success, on a failing command, on Ctrl-C and after the traceback of an unhandled exception.
- [ ] The severity's mark is on the first line and the other lines are indented under it. Nothing prints when there are no entries. An error entry does not change the exit code.
- [ ] In GitHub Actions, warning and error entries print as annotations carrying the first line.
- [ ] Every `_BAKE_*` environment variable is stripped from the commands bake runs, each has one constant in the settings module, and `CODING_STANDARDS.md` states the setting versus internal variable rule.
- [ ] `GLOSSARY.md` has **Run summary**.
- [ ] Tested through the bake CLI with the `run_cli` fixture.
