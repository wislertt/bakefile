# 05: Workflow seam and `ZervFlowFactory`

Status: resolved
Blocked by: 04

Spec: [../spec.md](../spec.md), Workflow seam (stories 37 to 44).

## What to build

The Workflow part of `CONTRIBUTING.md` is an optional seam: a method on the shared seam base that returns text or nothing. A new class `ZervFlowFactory`, which inherits `ZervFlowGitHubActionsSpace` and the shared seam base, fills it with facts derived from the flow's settings: the release branch, the checks CI runs, and how a version and a release come about. A repo's own bakebook class can fill the seam too. With no class filling it there is no Workflow section and no error. It is not a Factory slot. See the Factory design doc (`src/bakelib/factories/README.md`), "Workflow is an optional seam". The exact wording is a draft.

## Acceptance criteria

- [x] Main seam, three bakebooks: with `ZervFlowFactory` the section holds the derived text; with a bakebook override it holds the override; with neither the file has no Workflow heading.
- [x] Changing the release branch setting changes the text.
- [x] A Factory bakebook that lists plain `ZervFlowGitHubActionsSpace` syncs with no section and no error.
- [x] A bakebook with `ZervFlowGitHubActionsSpace` and no Factory behaves as before.
- [x] The slot check does not count `ZervFlowFactory` as a slot variant.
- [x] The doc's marks for the Workflow part are removed.
