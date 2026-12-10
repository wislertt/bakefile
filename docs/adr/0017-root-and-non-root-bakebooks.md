# Root and non-root bakebooks: a non-root bakebook leaves repo-level content to the root

A company Space can turn managed content on once for every repo built on it. A `bakefile.py` in a service directory built on that Space would then write a second `.gitignore` and `bake.lock`, and could install git hooks or write workflows where git and GitHub never read them.

A bakebook is a Root bakebook when its directory holds a `.git` entry or is in no git repo; otherwise it is a Non-root bakebook. Bake works this out itself. A non-root bakebook keeps `bake_manage_content` as set but writes only the managed files that belong in its own directory. A Space made only for the repo root sets `repo_root_only`, and listing it in a non-root bakebook fails at load. A company Space that mixes both kinds splits into a root Space and a service Space.

## Considered Options

- **Force the switch off in a non-root bakebook.** Rejected: it could then never manage a file of its own directory, and a company Space could not set the switch once.
- **Mark non-root bakebooks by hand (a class attribute).** Rejected: the `.git` entry already says it, and a forgotten mark writes a stray `.gitignore`.
- **Ask git (`git rev-parse --show-toplevel`).** Rejected: a subprocess at every load for what one directory check answers.
- **Skip repo-root-only Spaces silently in a non-root bakebook.** Rejected: a Space listed and doing nothing hides a misplaced Space.
