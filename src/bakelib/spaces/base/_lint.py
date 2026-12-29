from functools import partial
from pathlib import Path
from typing import ClassVar, Unpack

import typer

from bake import CmdType, SteppedOptions, console, stepped_command
from bake.ui.run.result import exit_code
from bakelib.utils._release_age import ReleaseAgeFile, WritableReleaseAgeFile
from bakelib.utils.project_dir import in_project_dir, project_cwd

from ._migrations import _MigrationsSpace
from .steps import LINT_DEFAULT_TIER, LINT_PHASES, LINT_TIERS, LintStep, LintSteps

OXFMT_SUFFIXES = ("js", "jsx", "ts", "tsx", "css", "json", "json5", "yaml", "yml", "md", "mdx")


class _LintSpace(_MigrationsSpace):
    release_age_days: ClassVar[int | None] = 1

    def _get_release_age_files(self, days: int) -> list[ReleaseAgeFile]:
        _ = days
        return []

    def _release_age_files(self) -> list[ReleaseAgeFile]:
        days = self.release_age_days
        return [] if days is None else self._get_release_age_files(days)

    def _sets_release_age(self) -> bool:
        # a plain annotation makes it a field, which pydantic takes out of vars()
        is_field = "release_age_days" in type(self).model_fields
        # the default alone never argues with a value the repo already has
        return is_field or any(
            "release_age_days" in vars(cls) for cls in type(self).__mro__ if cls is not _LintSpace
        )

    @staticmethod
    def _release_age_fix(file: ReleaseAgeFile, value: object | None) -> str:
        if value is not None:
            return "change one of the two by hand"
        if isinstance(file, WritableReleaseAgeFile):
            return "run `bake setup-dev --no-tiers --include release-age` to add it"
        return "run `bake mc sync` to add it" if file.added_by_setup_dev else "add it by hand"

    def _check_release_age(self) -> None:
        strict = self._sets_release_age()
        wrong = [
            (file, value)
            for file in self._release_age_files()
            if (value := file.value()) != file.wanted
            and (strict or (value is None and file.added_by_setup_dev))
            and not (value is None and file.waits_for())
        ]
        for file, value in wrong:
            found = "is missing" if value is None else f"is {value!r}"
            fix = self._release_age_fix(file, value)
            # by default, a release that turns a day old must not fail an unchanged commit
            report = console.error if strict else self.ctx.summary.warning
            report(
                f"{file.path.as_posix()}: {file.key} {found}, but release_age_days = "
                f"{self.release_age_days} needs {file.wanted!r}: {fix}",
                markup=False,
            )
        if wrong and strict:
            raise typer.Exit(1)

    def _command_lint_step(
        self,
        command: str,
        *,
        at: str,
        tier: str = "slow",
        parallel: bool = False,
        cwd: str | None = None,
    ) -> LintStep:
        return LintStep(lambda: self.ctx.run(command, cwd=cwd), at=at, tier=tier, parallel=parallel)

    def _check_or_fix(self, check: CmdType, fix: CmdType, cwd: str | None = None) -> None:
        if self.ctx.run(check, cwd=cwd, check=False).returncode == 0:
            return
        fixed = self.ctx.run(fix, cwd=cwd, check=False)
        console.error(
            "If files changed, run `bake lint` again. Fix by hand what the tool could not fix."
        )
        raise typer.Exit(exit_code(fixed.returncode) or 1)

    def _lint_standalone_bakefile(self) -> None:
        self.ctx.run("bakefile lint")

    @stepped_command(help="Run linters and formatters")
    def lint(self, **_: Unpack[SteppedOptions]) -> LintSteps:
        return self._get_lint_steps()

    def _get_lint_steps(self) -> LintSteps:
        pre_format = partial(LintStep, tier="fast", at="pre-format", parallel=True)
        formatter = partial(LintStep, tier="fast", at="format")
        return LintSteps(
            {
                "expired-migrations": pre_format(
                    self._fail_on_expired_migrations,
                    help="Fail on an expired Migration this project defines",
                ),
                "pending-migrations": pre_format(
                    self._fail_on_pending_migrations, help="Fail while a Migration waits to apply"
                ),
                # first of the writers: a later `uv run` would update a stale uv.lock and pass
                "uv-lock": formatter(self._uv_lock),
                "oxfmt": formatter(self._oxfmt),
                "toml-sort-mise": formatter(self._toml_sort_mise),
                **(
                    {
                        "release-age": LintStep(
                            self._check_release_age,
                            tier="fast",
                            at="check",
                            parallel=True,
                            help="Check each tool's config file for the release_age_days delay",
                        )
                    }
                    if self.release_age_days is not None
                    else {}
                ),
                # a writer: bakefile lint runs ruff format and ruff check --fix on bakefile.py
                **(
                    {"pep723-bakefile-lint": formatter(self._lint_standalone_bakefile)}
                    if self.ctx.obj.is_standalone_bakefile
                    else {}
                ),
            },
            phases=LINT_PHASES,
            tiers=LINT_TIERS,
            default_tier=LINT_DEFAULT_TIER,
        )

    def _get_uv_lock_dirs(self) -> list[str]:
        return ["."]

    def _uv_lock(self) -> None:
        for folder in self._get_uv_lock_dirs():
            if Path(in_project_dir(folder, "uv.lock")).exists():
                self._check_or_fix("uv lock --check", "uv lock", cwd=project_cwd(folder))

    def _oxfmt(self) -> None:
        # oxfmt rewrites the dependency locks there and mise then rejects their digests
        oxfmt = (
            "oxfmt --no-error-on-unmatched-pattern "
            f'"**/*.{{{",".join(OXFMT_SUFFIXES)}}}" "!**/.mise/locks/**"'
        )
        self._check_or_fix(f"{oxfmt} --check", oxfmt)

    def _toml_sort_mise(self) -> None:
        files = " ".join(name for name in (".mise.toml", "mise.toml") if Path(name).exists())
        if files:
            sort = "uv run toml-sort --sort-inline-arrays --sort-table-keys"
            self._check_or_fix(f"{sort} --check {files}", f"{sort} --in-place {files}")
