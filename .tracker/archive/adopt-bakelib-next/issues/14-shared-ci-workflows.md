# 14: Shared CI workflows

**What to build:** Every project on the zerv flow gets one shared `test.yml` and `pre-commit.yml` filled from the stack Spaces it lists, so a Node or Rust repo needs no hand-written workflow and a new stack needs no new copy (spec: Shared CI workflows, user stories 44 to 54; prototype on branch `prototype/shared-ci` (deleted once the work shipped)).

A CI step carries its secrets. Shape from the prototype, with secrets added after it:

```python
@dataclass(frozen=True)
class CiStep:
    phase: Literal["before_tools", "after_install", "after_test"]
    text: str
    workflows: frozenset[Literal["test", "pre-commit"]] = frozenset({"test", "pre-commit"})
    secrets: frozenset[str] = frozenset()
```

**Blocked by:** 09, 11, 13

**Status:** resolved

- [x] `BaseSpace` methods for CI steps, test matrix axes and test inputs, extended with `super()`
- [x] One `test.yml` and one `pre-commit.yml` template for every stack, in the naming convention, with template hooks for install, cache paths, steps by phase, matrix and `workflow_call` inputs and secrets; cache key files and the matrix part of the cache key are bakefile values
- [x] `publish.yml` installs through the install commands
- [x] The zerv flow Space fills them in `_get_zerv_flow_jobs()`; the caller `test` job in ci and cd passes exactly the secrets of the selected steps (none for Bun)
- [x] `PythonSpace` supplies the version matrix and inputs, `set-python-version`, `setup-path`, Codecov and SonarQube with their secrets
- [x] Dropping `sonarqube-scan` by name removes the step, its secret declaration and the secret passed by the caller job
- [x] `ZERV_FLOW_PYTHON` is renamed `ZERV_FLOW`; `ZERV_FLOW_PYTHON_LIB` adds `publish-pypi`
- [x] Expected outputs for Python, Bun, Npm, Rust and Python plus Bun; `jactionlint` passes on all
- [x] ADR 0011 records the stack-built `test` job as the one exception to fixed job text; zerv flow docs updated

## Comments

- Ticket 12's `concurrency` and `permissions` blocks for `test.yml` and `pre-commit.yml` are delivered here (ticket 12 owns the other workflow templates). `permissions` defaults to `contents: read`; `concurrency` is empty by default under `# (editable) concurrency`, the same marker ticket 12 gave `publish.yml`, since a group on the called workflow would collide with ci and cd's.
- The flow fills only bakelib's own `test.yml`, `pre-commit.yml` and `publish.yml` (the `ManagedFile` equals the shipped one), and swaps a caller job only where it equals the shipped `ZERV_TEST` or `ZERV_PRE_COMMIT`. `pre-commit` gets the same secret handling as `test`, so a pre-commit step with a secret works.
- `_get_ci_test_inputs()` returns input name to YAML body. An input that no step or matrix axis reads is left out, so dropping `sonarqube-scan` also drops `target_python_version` (jactionlint pedantic flags an unused input).
- Install and the CI step text are whole steps inserted at hooks (`install`, `before_tools`, `after_install`, `after_test`), so a stack with no install command (Rust) gets no empty step. A `uses:` pin in a step becomes `pin_<job>_<owner>_<repo>`, numbered on a repeat.
- `BunSpace` and `NpmSpace` install with `--ignore-scripts` (setup-dev too, since the commands are shared): jactionlint pedantic rejects the unguarded install, and the PoC used the flag.
- Jobs file `python.yml` is split into `checks.yml` (test, pre-commit) and `python-lib.yml` (publish-pypi); `ZERV_PYTHON_WORKFLOWS` is renamed `ZERV_WORKFLOWS`.
- A project with no stack Space and no lockfile gets `hashFiles('')`; not a supported setup, left as is.
