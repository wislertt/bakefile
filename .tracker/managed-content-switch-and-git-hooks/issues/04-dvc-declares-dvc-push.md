# 04: DVC declares dvc-push through the protocol

**What to build:** `DvcSpace` declares its `dvc-push` git hook at the pre-push stage as data, so any hook tool installs it, and bake refuses at load to drop a declared git hook silently: with no hook tool, or with a hook tool that cannot write it because managed content is off. This keeps `bake dvc gc --cloud` safe (spec: DVC, Load checks; user stories 25, 26, 35, 41, 42; ADR 0016).

**Blocked by:** 03

**Status:** ready-for-agent

- [ ] `DvcSpace` declares `dvc-push` (command `bake dvc push`, stage pre-push) and no longer carries raw pre-commit YAML or its own pre-push install step
- [ ] With `PreCommitSpace` and the switch on, the rendered config has `dvc-push` at pre-push with its options block, and setup-dev installs the pre-commit and pre-push stages
- [ ] A declared git hook other than `lint` with no hook tool fails at load, naming the hook and telling the project to list `PreCommitSpace`
- [ ] A hook tool, managed content off and a declared git hook other than `lint` fails at load
- [ ] `PreCommitSpace` alone with the switch off still loads (only `lint` declared)
