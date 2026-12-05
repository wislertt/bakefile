---
status: accepted, supersedes ADR-0012, amended by ADR-0017 (a non-root bakebook manages only the files of its own directory)
---

# Managed content is a switch on `BaseSpace`, off by default

ADR 0012 made managed content a Space, `ManagedContentSpace`, on only when a bakebook lists it, and built every Space that declares managed files on it. Most Spaces a project lists are such Spaces (GitHub Actions and so security and zerv flow, Renovate, DVC), so managed content was on in nearly every repo with no way to turn it off for the whole repo; detaching every file still left the `mc` commands and steps running. The split also left the gitignore hooks half on `BaseSpace`, required listing `ManagedContentSpace` after the Spaces built on it, and let an override of `_get_managed_files()` on a Space not built on it go silently unread.

Managed content is part of `BaseSpace` again, behind `bake_manage_content`, a class attribute a bakebook sets in `bakefile.py`. It is off by default, so upgrading bakelib never starts writing files into a repo, and it is a `ClassVar`, not a pydantic field, so no environment variable can set it and CI and a laptop cannot disagree (the problem ADR 0012 named in ADR 0006's toggle). It keeps the name from `v0.0.94`, so existing bakefiles need no change.

While it is off, bake hides the `mc` group (running it still gives the "managed content is off" error), adds none of the managed-content steps (ADR 0013), and leaves managed files and `bake.lock` as they are: off means bake does not touch them, and turning it back on goes through the normal sync. A Space whose only job is writing files (zerv flow, security, Renovate) carries a marker, `files_only`, and fails at load while the switch is off, so a Space cannot silently write nothing; `GitHubActionsSpace` keeps working. The check runs when `bakefile.py` creates the bakebook, not when a class is defined, so a Space built on a files-only Space (a company Space on zerv flow) needs nothing extra, and a bakebook cannot step around the check by setting the marker itself.

`DvcSpace` does not keep working with the switch off, against the first aim of turning managed content off while still listing DVC. It declares the `dvc-push` git hook (ADR 0016), and the hook-tool load checks win: `dvc-push` is what keeps `bake dvc gc --cloud` safe, and a hook tool can deliver it only through the managed config. So a bakebook listing `DvcSpace` must list a hook tool (`PreCommitSpace`) and set `bake_manage_content = True`, or it fails at load.

## Considered Options

- **Keep `ManagedContentSpace` and add an off switch to it.** Rejected: it keeps the split gitignore hooks, the base-order rule and the unread-override gap for no gain once a switch exists.
- **Keep `ManagedContentSpace` and stop building file-writing Spaces on it.** Rejected: the files-only Spaces would then have to require it anyway, and every Space would still need `BaseSpace` hooks to declare files, which is this design with an extra class.
- **On by default.** Rejected: an upgrade would start writing `.gitignore` and CI files into repos that never asked; the files-only load error makes the switch easy to find.
