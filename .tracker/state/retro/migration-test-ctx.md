# A Migration test that edits files needs `real_ctx` and a chdir

Label: Navigation
Seen: 2026-12-19

`mock_ctx` is a dry run, and `real_ctx` (`tests/unit/conftest.py`) runs commands in `tmp_path` without changing the process's directory, so a Migration test whose `apply` renames files by relative `Path` needs `real_ctx` and `monkeypatch.chdir`; `tests/README.md` does not say so.
