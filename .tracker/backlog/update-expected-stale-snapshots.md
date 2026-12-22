# `bake update-expected` leaves stale snapshots behind

Status: needs-triage

Raised by the 2026-12-22 retro.

## Problem

A snapshot's file name holds its Space's class name (`ci.yml@<Class>.expected`), so renaming a Space, or giving it output of its own, leaves stale files. `assert_no_stale_expected` in `src/bakelib/managed_content/testing.py` always raises, in update mode too, so they are deleted or renamed by hand.

## Evidence

Three sightings, all 2026-12-21, in the work on the `dora` spec.

## Proposal

When `BAKE_UPDATE_EXPECTED=1`, delete the stale files the method lists instead of raising. This changes what users of the template test suite get.
