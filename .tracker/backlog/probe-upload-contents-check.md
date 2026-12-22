# Check what the registry probes upload

Status: needs-triage

Raised by the 2026-12-23 retro.

## Problem

The tests in `tests/e2e/registry/test_publish_auth.py` send a real package to TestPyPI and crates.io. Only two things are asserted about it: the TestPyPI probe's `pyproject.toml` has no `authors`, and the crate lists no compiled Python. No test would catch an absolute path or an identity that comes in another way.

## Evidence

Three sightings, all 2026-12-23, each a different leak, all fixed: the git name and email that `uv init --lib` copies into `authors`, the absolute wheel path in `pyproject.toml` and `uv.lock`, and `__pycache__/*.pyc`, which holds the absolute path of `bakefile.py`.

## Proposal

Before each upload, build the archives and fail when any file in them holds the sandbox's absolute path, the home folder, or the git `user.name` or `user.email`.
