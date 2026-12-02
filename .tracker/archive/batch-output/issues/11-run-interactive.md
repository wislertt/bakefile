# 11: `run(interactive=True)` runs a shell command on the real terminal

Status: ready-for-human

Blocked by: 10

Spec: [dogfood MetaBakebook, a modern batch display, and the console in the same look](../spec.md), stories 68i to 68n; the Implementation Decision on the terminal mode.

**Why:** `bake update` failed on 2026-12-01 in `brew upgrade --yes`: the Docker Desktop cask runs `sudo`, which stopped with `sudo: a terminal is required to read the password`. Every `run()` path starts its command with `start_new_session=True` (so Ctrl-C can kill the whole process tree), which leaves the command without a controlling terminal. `main` does the same, so this is not a regression of this branch. No command run by bake can prompt through `/dev/tty`: `sudo`, `ssh` host key and passphrase prompts, `gpg` pinentry, `git` credential prompts.

**What to build:** an `interactive=True` option on `run()` (and `ctx.run`) that starts the command as a plain child of bake's own terminal: same session and foreground process group, stdin, stdout and stderr inherited, no pty and no pipes.

```
❯ brew upgrade --yes
==> Upgrading docker-desktop
Password:                                  ← sudo reads from the real terminal
🍺  docker-desktop was successfully upgraded!
✓ brew upgrade --yes  1m48s
```

- [x] `run(..., interactive=True)` and `ctx.run(..., interactive=True)`: no `start_new_session`, no pty, stdin, stdout and stderr inherited; the child has a controlling terminal when bake has one (`os.ttyname(0)` works in the child)
- [x] Display: `❯ cmd` before the command (no spinner: nothing may draw while the command owns the terminal), then the command's own output, then `✓ cmd  time` or `✗ cmd  exit N  time`; `check`, `echo=False` and `dry_run` behave as for a streamed command
- [x] Ctrl-C: the terminal sends SIGINT to bake and the command together; bake holds it while it waits, lets the command handle it, then raises `KeyboardInterrupt` (exit 130) once the command ends, whatever its exit code (amended on build: a command that traps Ctrl-C and exits 1 must still stop bake); a command exiting 130 raises it too. Works with the macOS Ctrl-C wait fix of `2a5391f`
- [x] `ValueError` for options that need bake to read the output: `capture_output=True`, `stream=False`, `collapse=True`, `redact=True`
- [x] Inside a collapsing step: the step's window stops before the command and starts again after it; the command's `❯` and result lines print above the window and are kept in the step's failure record
- [x] In a parallel batch: not offered (two commands cannot share the keyboard)
- [x] Windows: same option, plain inherited `Popen` (there is no session to leave)
- [x] bakelib: `brew upgrade --yes` in `src/bakelib/utils/_brew.py` runs with `interactive=True`
- [x] Unit tests at the run seam, the command run under a pty: the child sees a terminal, the result lines, the `ValueError` cases, dry run; Ctrl-C gives exit 130 and leaves no child behind
- [x] `run-interactive` scene in `bake console-demo` running `tty || true` (prints the device on a terminal, `not a tty` in CI), included in `all`
- [x] Docs: `src/bake/ui/README.md`, the `run()` docstring of `interactive`, `docs/site/concepts/context.mdx`, and the demo scene list in the spec
- [ ] Real run: `bake update` upgrading a cask that needs `sudo` prompts for the password and passes

## Comments

Chosen on 2026-12-01 over making `brew upgrade` failures non-fatal (that hides real failures). Effort estimate: half a day to a day; the Ctrl-C handling is the risky part.

Name `interactive` chosen on 2026-12-01 over `tty`: bake's default path already gives a command a pty, and `tty` means "allocate a pty" in `docker run -t` and `ssh -t`, the opposite of this mode. `interactive` names what the caller needs. It differs from `console.is_interactive`, which asks whether bake's own output is a live terminal; an `interactive=True` command still gets the keyboard when bake's output is piped.

Decided on 2026-12-01: `bake update` keeps upgrading casks (`brew upgrade --yes`, not `--formula`), since it updates the whole platform.

Built on 2026-12-01. A timeout kills only the command (`proc.kill()`): `killpg` would hit bake's own process group, so children a shell started can outlive it. Inside a collapsing step the `❯` and result lines print above the window and also show in it once it resumes, until newer output pushes them out. Left open: the real `bake update` run, which needs a password typed.
