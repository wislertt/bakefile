import os
import re

import typer

from bake import console

# the Deploy units the root declares for a SubBakebook run, comma-joined
ENV__BAKE_DECLARED_DEPLOY_UNITS = "_BAKE_DECLARED_DEPLOY_UNITS"

_UNIT_SEGMENT = r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}"
# a Non-root bakebook's unit is its folder, so "/" joins name segments
DEPLOY_UNIT = re.compile(rf"{_UNIT_SEGMENT}(?:/{_UNIT_SEGMENT}){{0,20}}")


def is_deploy_unit(unit: str) -> bool:
    return bool(DEPLOY_UNIT.fullmatch(unit)) and ".." not in unit


def deploy_unit_problem(unit: str) -> str | None:
    if is_deploy_unit(unit):
        return None
    return (
        f"{unit!r} is not a valid Deploy unit: a unit is names of letters, digits, '.', '_' "
        "or '-' joined by '/'. Set service_name on the bakebook, or deploy_units= on its "
        "SubBakebook entry in the root bakebook"
    )


def require_valid_deploy_units(units: set[str]) -> set[str]:
    problems = [p for unit in sorted(units) if (p := deploy_unit_problem(unit)) is not None]
    for problem in problems:
        console.error(problem, markup=False)
    if problems:
        raise typer.Exit(1)
    return units


# a base of RootDeployEventsSpace and MetaBakebook, so MetaBakebook's override wins in any order
class SubDeployUnitsHook:
    def _get_sub_deploy_units(self) -> set[str]:
        return set()

    # the Env a root command runs at; MetaBakebook reads its env_var_name instead of ENV
    def _selected_env(self) -> str:
        return os.environ.get("ENV", "")
