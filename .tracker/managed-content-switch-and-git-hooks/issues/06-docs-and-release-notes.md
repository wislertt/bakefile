# 06: Docs and release notes

**What to build:** The docs describe the managed-content switch, the hook-tool protocol and `PreCommitSpace`, and the release notes give downstream repos their upgrade path (spec: Docs and release notes; user stories 49, 51, 52).

**Blocked by:** 02, 04, 05

**Status:** ready-for-agent

- [ ] Managed content and Spaces doc pages describe the switch, files-only Spaces, git hooks, hook tools and `PreCommitSpace`
- [ ] Release notes in this feature's tracker directory (folded into #176's if they ship together) cover: switch off by default and how to turn it on; files-only Spaces need it on; list `PreCommitSpace` to keep git hooks; the DVC hook block moving to fixed text plus options; the `pre-commit` to `lint` workflow and the branch-protection required check
- [ ] Glossary and ADRs 0006, 0012, 0015, 0016 still match the shipped code
