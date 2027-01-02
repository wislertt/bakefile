# Space design

The Spaces: the bakebook classes a repo inherits to get its lint, setup and update tasks.

## Principles

The first is about `bake lint`. The other eight say what becomes a class, what it inherits and who owns which text, each with a test to run on the class you are adding. Their reasons are in `docs/adr/0030-languages-tools-and-flows-meet-in-basespace-hooks.md`.

1. **`bake lint` is run until it passes.** A built-in format step that finds something wrong fixes it and fails the run (`_check_or_fix` in `base/_lint.py`), the same locally, under pre-commit and in CI. When another run gets past a problem, leave it: add no ordering, retries or if/else to finish in one run, because that logic would have to be repeated for every formatter and linter. Add code only when running again never passes, or gives a wrong result.
2. **A thing gets its own class when a repo can want it, or not want it, apart from its host.** A service that needs an account, a secret or a project set up outside the repo always gets one. Otherwise a value the repo may change is a class attribute, a structure it may change is a hook it overrides, and a thing with no choice per repo is a function.
    - Test: name a repo that lists the host and does not want this, or one that wants this without the host.
    - Example: `CodecovSpace` is a class, because a Python repo may have no Codecov project and a Rust repo may have one. `release_age_days` is a class attribute.
    - Exception: `MediaDvcSpace` only sets `dvc_track_globs` on `DvcSpace`.
3. **The kind follows what the class is built on.** The suffix then follows the kind (`docs/adr/0010-four-kinds-of-reusable-bakebook.md`).
    - Test: what does it override or add? A `BaseSpace` hook makes it a Space, and a part of a Factory makes it a Factory. Commands on a bare `Bakebook` make it a Utils, and variables alone make it a Vars. Being bound to one Env makes it an Env Bakebook, and values alone on `BakebookMixin` make it a Mixin. Only the default of a shared hook makes it a Hook class.
    - Example: `CleanUtils` adds `bake clean` to any Bakebook, so it is no Space.
4. **Every switch is written in the bakebook, never detected.** A reader of the bakebook sees what the repo uses. A switch takes one of three forms:
    - A class says what the repo uses, such as `SonarQubeSpace`.
    - A class attribute says how the listed classes behave. It sits on the one class it changes (`ci_build` on `ZervFlowGitHubActionsSpace`), or on the lowest base they share when it changes many (`bake_manage_content` on `BaseSpace`).
    - A Mixin is a named set of values for a choice that several bakebooks share. It covers one subject and is listed before the class it sets: `class MyBakebook(LongWaitMixin, PythonSpace)`, where `LongWaitMixin(BakebookMixin)` sets `release_age_days = 14`. A value one repo needs stays a line in its own bakebook.
    - Test: when it is off, does one nameable thing go away? Then it is a class. Do the listed things stay and act differently? Then it is a class attribute.
    - A class that cannot work where it is listed fails and says what to list. It fails at load when the class line shows the problem (`check_ci_tests_are_written`), and at sync when only the rendered files do (`_check_report_steps_run`).
    - Exception: a listed class may read its own project to choose how its commands run, as `PythonSpace` does for the test folders that exist. It turns on no other tool.
5. **A Space inherits another listable Space only to call it or narrow it, and has that Space's name in its own.** In every other case it overrides a hook.
    - Test: would it load and make sense without that Space? Then that Space is no base of it.
    - Example: `PythonLibSpace` extends `PythonSpace`. `RenovateSpace` extends `BaseSpace` alone.
    - A base no repo lists as it is, such as `BaseNodeSpace` under `NpmSpace`, need not be in the name. `ZervFlowFactory` keeps only the `ZervFlow` of `ZervFlowGitHubActionsSpace`.
6. **A shared hook has one default, on the lowest base its users share.** The default returns nothing, or what that base itself needs, as `_get_mise_tools()` does. "Shared hooks" in `CODING_STANDARDS.md` has the rest of the rule.
    - Test: does every class that overrides or calls the hook inherit the one class that holds the default? An override may replace the default without calling `super()`.
    - Example: `SubDeployUnitsHook` holds the default for `MetaBakebook` and `RootDeployEventsSpace`, which share no other base that could.
7. **A language names only its toolchain, a tool or service names only itself, and a flow names neither.** They meet in the hooks of `BaseSpace`. What is true only of a pair goes in a class or value named for both, such as `PythonLibSpace` for Python and PyPI or `ZERV_FLOW_PYTHON_LIB`.
    - Test: search the class's module for names from another layer.
    - Example: `PythonSpace` names `coverage.xml` in `_get_ci_report_files()` and not who reads it.
    - A language or tool may write a GitHub Actions step in a `CiStep`, with the constants in `base/steps.py`. It names no job of a flow, no section and no workflow path.
    - Exceptions: `SecurityGitHubActionsSpace` names trivy and gitleaks in its fixed workflow. The `build.yml` of the zerv flow has a `python_version` input. `SonarQubeSpace` turns off the scanner's own Clippy run, which would run a project's `build.rs` beside the job's `id-token`. A Migration may read workflow files until it expires, and an error may name the class to list.
8. **The class named for the program that reads a file declares the file.**
    - Test: which program reads it?
    - Example: `CodecovSpace` declares `.codecov.yml`.
    - Exceptions: `ZervFlowGitHubActionsSpace` declares `.releaserc.mjs`, because semantic-release is part of that flow. `BaseSpace` declares the files no Space is named for, such as `.gitignore`.
9. **A class adds to another class's file through a data hook, never with `insert()`.** `insert()` and `set_default()` are for the class that declares the file and its subclasses. This is how "A Space declares, one Space writes" in `docs/reference/design-principles.md` holds for files.
    - Test: is the class that adds the text a subclass of the file's owner?
    - Example: `DvcSpace` returns its hooks from `_get_git_hooks()`, and `PreCommitSpace` writes them.

## Adding a Space

1. Check that any repo could want it ("Library scope" in `docs/reference/design-principles.md`). If not, it goes in that repo's `bakefile.py`.
2. Decide whether it is a class (principle 2), which kind (3) and which layer (7).
3. Start from `BaseSpace` alone, and add a base only when principle 5 asks for it.
4. Pick the hooks by what it brings:
    - A tool run locally: `_get_mise_tools()`, `_get_required_cli_tools()`, and a lint, test, setup or update step or a command of its own.
    - A step in a shared workflow: `_get_ci_steps()`, with `_get_ci_test_inputs()`, `_get_ci_cache_paths()` or `_get_ci_report_files()` for what the step needs.
    - Its own config file: `_get_managed_files()` (principle 8; `src/bakelib/managed_content/README.md` holds the design). Set `files_only` when the class does nothing else, and `repo_root_only` when it belongs only at the repo root.
    - Something in another class's file: that class's data hook (principle 9). Add a new hook only when the need is general, and place it by principle 6.
5. Where it cannot work, make it fail and say what to list (principle 4).
