from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, ClassVar, Literal

import typer

from bake import Step, Steps, command, console
from bake.ui.rows import echo_line
from bakelib.spaces.base.deployable import _DeployUnitSpace
from bakelib.utils.data_branch import DataBranchError, write_data_branch
from bakelib.utils.deploy_units import SubDeployUnitsHook, require_valid_deploy_units

from .capture import StorageBranchSetting
from .record import STORAGE_FOLDER
from .regressed_in import TRAILER, check_body, squash_message
from .report import (
    build_report,
    file_count,
    markdown_report,
    month_period,
    prune_paths,
    read_stored_events,
    render_pruned,
)
from .root_checks import with_root_check_events
from .terminal import print_pruned, print_report

PR_BODY_ENV = "PR_BODY"
PR_TITLE_ENV = "PR_TITLE"
PR_NUMBER_ENV = "PR_NUMBER"


ReportFormat = Literal["pretty", "markdown"]


def _prune_message(_added: Sequence[str], removed: Sequence[str]) -> str:
    return f"chore(deploy-events): prune {file_count(len(removed))} from {STORAGE_FOLDER}/"


# the job summary renders Markdown, and the log shows the chosen format
def _publish(
    markdown: str,
    pretty: Callable[[], None],
    summary: Path | None,
    *,
    output_format: ReportFormat,
    dry_run: bool,
) -> None:
    if output_format == "markdown":
        echo_line(markdown.removesuffix("\n"))
    else:
        pretty()
    if summary is not None and not dry_run:
        with summary.open("a", encoding="utf-8") as file:
            file.write(markdown)


class RootDeployEventsSpace(_DeployUnitSpace, StorageBranchSetting, SubDeployUnitsHook):
    deploy_events_keep_days: ClassVar[int] = 183
    deploy_events_fix_window_days: ClassVar[int] = 14

    def _records_deploy_events(self) -> bool:
        return True

    # each step may be a RootCheckStep, whose units= names the Deploy units it checks
    def _get_root_check_deploy_steps(self) -> Steps[Step]:
        return Steps()

    def _root_check_deploy(self) -> Steps[Step]:
        steps = self._or_no_checks(self._get_root_check_deploy_steps())
        return with_root_check_events(self, steps)

    def _get_deploy_units(self) -> set[str]:
        flow_units = self._get_flow_deploy_units()
        sub_units = self._get_sub_deploy_units()
        # a root that only runs its SubBakebooks deploys no unit of its own unless it names one
        own = self._get_own_deploy_units(named_only=bool(sub_units) and not flow_units)
        return own | flow_units | sub_units

    @command(
        help="Check the Regressed-in trailers of a pull request body. Regressed-in: vX.Y.Z "
        "(<unit>@vX.Y.Z in a repo with several Deploy units) means users saw degraded service "
        "from vX.Y.Z and it needed an unplanned fix; a fix "
        "for a defect no user saw, or planned work, does not carry it"
    )
    def check_regressed_in(
        self,
        body: Annotated[
            str, typer.Option(envvar=PR_BODY_ENV, help="The pull request body to check")
        ] = "",
        title: Annotated[
            str,
            typer.Option(
                envvar=PR_TITLE_ENV,
                help="The pull request title, which the squash commit's message starts with",
            ),
        ] = "",
        number: Annotated[
            str | None,
            typer.Option(
                envvar=PR_NUMBER_ENV, help="The pull request number GitHub adds to the title"
            ),
        ] = None,
    ) -> None:
        message = squash_message(title, body, number=number)
        checked = check_body(
            self.ctx, message, units=require_valid_deploy_units(self._get_deploy_units())
        )
        for problem in checked.problems:
            console.error(problem, markup=False)
        if checked.problems:
            raise typer.Exit(1)
        if checked.tags:
            console.success(f"{TRAILER} names tags on origin: {', '.join(checked.tags)}")

    @command(help="Report a month of DORA metrics from the deploy events")
    def deploy_report(
        self,
        month: Annotated[
            str | None,
            typer.Option(help="The month to report, as YYYY-MM [default: the previous month, UTC]"),
        ] = None,
        prune: Annotated[
            bool,
            typer.Option(
                help="Then delete from deploys/ on the storage branch, in one commit, events of "
                "an older format at any age, and files older than deploy_events_keep_days: "
                "events, files not at the path their content gives and files that are not a "
                "deploy event, leaving a newer schema's files"
            ),
        ] = False,
        output_format: Annotated[
            ReportFormat,
            typer.Option(
                "--format",
                help="pretty prints styled text, plain when piped or under NO_COLOR; "
                "markdown prints what a CI job summary gets",
            ),
        ] = "pretty",
    ) -> None:
        now = datetime.now(UTC)
        try:
            period = month_period(month, now)
        except ValueError as exc:
            raise typer.BadParameter(str(exc), param_hint="--month") from exc
        stored = read_stored_events(self.ctx, self.bake_data_branch)
        for warning in stored.warnings:
            console.warning(warning, markup=False)
        fix_window = timedelta(days=self.deploy_events_fix_window_days)
        ci = self._get_ci_context()
        summary = ci.summary_file()
        report = build_report(stored.events.values(), period, fix_window, now)
        _publish(
            markdown_report(report),
            lambda: print_report(report),
            summary,
            output_format=output_format,
            dry_run=self.ctx.dry_run,
        )
        if not prune or stored.tip is None:
            return
        doomed = prune_paths(stored, now - timedelta(days=self.deploy_events_keep_days))
        if not doomed:
            return
        branch = self.bake_data_branch
        if self.ctx.dry_run:
            _publish(
                render_pruned(branch, doomed, None, done=False),
                lambda: print_pruned(branch, doomed, None, done=False),
                summary,
                output_format=output_format,
                dry_run=True,
            )
            return
        try:
            written = write_data_branch(
                self.ctx,
                branch,
                folder=STORAGE_FOLDER,
                message=_prune_message,
                delete={stored.entries[path] for path in doomed}.__contains__,
                identity=ci.committer,
            )
        except DataBranchError as exc:
            console.error(str(exc), markup=False)
            raise typer.Exit(1) from None
        # another session may have rewritten a doomed file since the scan, so the write decides
        removed = {path: doomed[path] for path in written.removed if written.commit is not None}
        _publish(
            render_pruned(branch, removed, written.commit, done=True),
            lambda: print_pruned(branch, removed, written.commit, done=True),
            summary,
            output_format=output_format,
            dry_run=False,
        )
        if written.commit is not None:
            console.success(
                f"Deleted {file_count(len(removed))} under {STORAGE_FOLDER}/ from {branch}"
            )
