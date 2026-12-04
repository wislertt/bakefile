# 06: Docs and release notes

**What to build:** The docs describe the managed-content switch, the hook-tool protocol and `PreCommitSpace`, and the release notes give downstream repos their upgrade path (spec: Docs and release notes; user stories 49, 51, 52).

**Blocked by:** 02, 04, 05

**Status:** resolved

- [x] Managed content and Spaces doc pages describe the switch, files-only Spaces, git hooks, hook tools and `PreCommitSpace`
- [x] Release notes in this feature's tracker directory (folded into #176's if they ship together) cover: switch off by default and how to turn it on; files-only Spaces need it on; list `PreCommitSpace` to keep git hooks; the DVC hook block moving to fixed text plus options; the `pre-commit` to `lint` workflow and the branch-protection required check
- [x] Glossary and ADRs 0006, 0012, 0015, 0016 still match the shipped code

## Comments

- 2026-12-04: Done.
    - Docs: `managed-content.mdx` ("Turning it on" rewritten for the switch, files-only Spaces and the DVC requirement; new "Git hooks" section for `_get_git_hooks()`, hook tools, the load checks and `PreCommitSpace`'s config; `lint.yml`, `ZERV_LINT` and the hook-tool CI step; `files_only = True` on the zerv flow company Space examples), `spaces.mdx` (Space list, step tables, examples no longer remove `pre-commit-install`/`pre-commit-autoupdate` from `PythonSpace`), `stepped-commands.mdx`, `examples/python-package.mdx`, the bakebook README `_get_zerv_flow_jobs()` row.
    - ADR 0015 amended: `DvcSpace` needs `PreCommitSpace` and the switch on (the load checks win over user story 6), and `files_only` set on a Space's own body. ADR 0016 got its status and the Space exemption (`_get_git_hooks()` declared on the class). ADR 0011 renamed to `lint`/`ZERV_LINT` with a status note. ADR 0006 and 0012 already matched. Glossary: added Files-only Space.
    - Release notes: `release-notes.md` in this directory.
    - Left alone: `CONTRIBUTING.md`'s generic cache example (a `pre-commit` job as illustration) and `docs/site/release-notes/step-model.mdx` (history).
