# `bake test` has no worker cap

Label: Repeated work
Seen: 2026-12-18

A run set `PYTEST_XDIST_AUTO_NUM_WORKERS=2` by hand to cap `-n auto` in the `pytest-unit` step of `bakefile.py`.
