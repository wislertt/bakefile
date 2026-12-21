from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, ClassVar

import typer

from bake import command, console
from bake.utils.settings import bake_settings
from bakelib.spaces.base.deployable import _DeployUnitSpace
from bakelib.utils.data_branch import write_data_branch
from bakelib.utils.deploy_units import SubDeployUnitsHook, require_valid_deploy_units

from .capture import DEPLOY_EVENTS_DIR, NO_CI_CONTEXT_HINT, StorageBranchSetting
from .record import RefusedEventsError, count_phrase, record_events
from .regressed_in import TRAILER, check_body, squash_message
from .report import month_period, old_event_paths, read_stored_events, render_report

PR_BODY_ENV = "PR_BODY"
PR_TITLE_ENV = "PR_TITLE"
PR_NUMBER_ENV = "PR_NUMBER"


def _publish(report: str, summary: Path | None, *, dry_run: bool) -> None:
    if dry_run or summary is None:
        console.echo(report, end="", soft_wrap=True, **console.VERBATIM)
        return
    with summary.open("a", encoding="utf-8") as file:
        file.write(report)


class RootDeployEventsSpace(_DeployUnitSpace, StorageBranchSetting, SubDeployUnitsHook):
    deploy_events_keep_days: ClassVar[int] = 183
    deploy_events_fix_window_days: ClassVar[int] = 14

    def _records_deploy_events(self) -> bool:
        return True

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

    @command(help="Commit the deploy events in deploy-events/ to the storage branch")
    def record_deploy_events(
        self,
        run_id: Annotated[
            str | None,
            typer.Option(help="Refuse every event whose run_id is not this CI run's id"),
        ] = None,
    ) -> None:
        ci = self._get_ci_context()
        try:
            if bake_settings.ci and not ci.is_ci:
                raise RefusedEventsError([NO_CI_CONTEXT_HINT])
            staged, written = record_events(
                self.ctx, DEPLOY_EVENTS_DIR, self.bake_data_branch, run_id=run_id, ci=ci
            )
        except RefusedEventsError as refused:
            for problem in refused.problems:
                console.error(problem, markup=False)
            console.error("Recorded none of the deploy events.", markup=False)
            raise typer.Exit(1) from None
        branch = self.bake_data_branch
        if staged == 0:
            message = f"No deploy event in {DEPLOY_EVENTS_DIR}/ to record."
        elif self.ctx.dry_run:
            message = f"Would record {count_phrase(staged)} on {branch}."
        elif written.commit is None:
            message = f"{branch} already holds the {count_phrase(staged)}."
        elif held := staged - len(written.added):
            message = (
                f"Recorded {count_phrase(len(written.added))} on {branch}; "
                f"it already held the other {held}."
            )
        else:
            message = f"Recorded {count_phrase(staged)} on {branch}."
        console.success(message, markup=False)

    @command(help="Report a month of DORA metrics from the deploy events, then delete old events")
    def deploy_report(
        self,
        month: Annotated[
            str | None,
            typer.Option(help="The month to report, as YYYY-MM [default: the previous month, UTC]"),
        ] = None,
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
        _publish(
            render_report(stored.events.values(), period, fix_window, now),
            ci.summary_file(),
            dry_run=self.ctx.dry_run,
        )
        if stored.tip is None:
            return
        cutoff = now - timedelta(days=self.deploy_events_keep_days)
        old = old_event_paths(stored.paths, cutoff)
        if not old:
            return
        if self.ctx.dry_run:
            console.info(f"Would delete {len(old)} events older than {cutoff:%Y-%m-%d}")
            return
        write_data_branch(
            self.ctx,
            self.bake_data_branch,
            message=f"chore(deploy-events): delete events older than {cutoff:%Y-%m-%d}",
            delete=old.__contains__,
            identity=ci.committer,
        )
        console.success(f"Deleted {len(old)} events older than {cutoff:%Y-%m-%d}")
