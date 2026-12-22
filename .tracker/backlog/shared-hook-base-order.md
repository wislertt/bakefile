# A hook shared by two Spaces can be hidden by base order

Status: needs-triage

Raised by the 2026-12-22 retro.

## Problem

When two Spaces each define a hook, the one listed first in a bakebook's bases hides the other's override. No written rule covers it.

## Evidence

Four sightings on 2026-12-20 and 2026-12-21, each solved separately:

- `_get_sub_deploy_units()` takes its default from `SubDeployUnitsHook` (`src/bakelib/utils/deploy_units.py`), since a default on `BaseSpace` would shadow `MetaBakebook`'s override.
- `_DeployUnitSpace` and `StorageBranchSetting` exist as shared bases for the same reason, and the root's `check-deploy` sits on `_DeployUnitSpace`.
- A new base on `DeployEventsSpace` broke the MRO of downstream bakebooks; a hook on `_ToolsSpace` replaced it.

## Proposal

One line in `CODING_STANDARDS.md`: a hook that two Spaces define takes its default from a base both share, with a test in both base orders.
