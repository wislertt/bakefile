import json
import shlex
import shutil
import string
import subprocess
import tarfile
import textwrap
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Literal, get_args

import typer

from bake import console
from bake.utils.settings import bake_settings
from bakelib.spaces.base.steps import DIST_DOWNLOAD_DIRS
from bakelib.spaces.lib.publisher import Publisher
from bakelib.spaces.lib.registry import NPM_REGISTRY, NPM_REVIEW_ADVICE, Retry
from bakelib.utils.dry_run import remove_tree

if TYPE_CHECKING:
    import zerv

    from bake.cli.common.context import Context

NpmRegistry = Literal["local-npm", "npm"]
LOCAL_NPM, NPM = get_args(NpmRegistry)
NPM_DIR = f"{DIST_DOWNLOAD_DIRS['merged']}/npm"
# a scoped package is private on its first publish unless told otherwise
NPM_ARGS = ("--registry", NPM_REGISTRY, "--access", "public")
PRERELEASE_TAG = "pre-release"
RELEASE_TAG = "latest"
# trusted publishing needs this npm CLI or later
MIN_NPM_CLI = (11, 5, 1)
MIN_NPM_CLI_TEXT = ".".join(map(str, MIN_NPM_CLI))
PULL_REQUEST_EVENT = "pull_request"
# the npm error code of a package that has no such name: an answer, not a failed lookup
NOT_FOUND = "E404"
# npm serves an upload minutes later; the waits of one job share this
NPM_RETRY_SECONDS = 10
NPM_RETRY_LIMIT_SECONDS = 1800
NPM_LOOKUP_LIMIT_SECONDS = 60
# npm's own retries outlast that limit, and its log file has a new name in every error
NPM_LOOKUP_ARGS = "--fetch-retries=0 --logs-max=0"
ALREADY_EXISTS = "cannot publish over the previously published versions"
# the words, since npm answers other conflicts with the same E409
STILL_HELD = "Cannot publish over previously staged version"
# npm publish takes each publishConfig key as its config, so https-proxy could send the token away
CHECK_TARBALLS = """\
npm_cli=$(npm exec -c "node -p process.env.npm_execpath")
node -e '
const [npm, registry, ...tarballs] = process.argv.slice(1);
// a tarball can hold several package.json files, and only npm knows which one it reads
const npmRequire = require("module").createRequire(npm);
const pacote = npmRequire("pacote");
const semver = npmRequire("semver");
const { execFileSync } = require("child_process");
const allowed = ["access", "provenance", "registry", "tag"];
const refuse = (...reason) => {
    console.error("error:", ...reason);
    process.exit(1);
};
const noPackage = (error) => {
    if (error.code !== "E404") throw error;
    return {};
};
(async () => {
    for (const tarball of tarballs) {
        const options = { fullMetadata: true, fullReadJson: true };
        // it throws on a name or version that npm view could take for a git repo and run
        const manifest = await pacote
            .manifest(tarball, options)
            .catch((error) => refuse(tarball, error.message));
        const { name, version, publishConfig } = manifest;
        const spec = name + "@" + version;
        const refused = Object.keys(publishConfig || {}).filter((key) => !allowed.includes(key));
        const keys = refused.map((key) => JSON.stringify(key)).join(", ");
        if (keys) refuse(tarball, "publishConfig has", keys, "but may set only", allowed);
        // the name and version that npm view gets come from this file
        const read = execFileSync("tar", ["-xzOf", tarball, "package/package.json"]);
        const packed = JSON.parse(read);
        if (packed.name !== name || packed.version !== version)
            refuse(tarball, "is", spec, "to npm, but not in its package/package.json");
        // npm skips its own guard of latest when --tag is set or its lookup fails
        if (!registry || semver.prerelease(version)) continue;
        const lookup = { registry, preferOnline: true, retry: 2 };
        const found = await pacote.packument(name, lookup).catch(noPackage);
        const latest = (found["dist-tags"] || {}).latest;
        if (!latest || semver.prerelease(latest) || found.versions[version]) continue;
        if (semver.gt(latest, version))
            refuse(spec, "is older than", name + "@" + latest + ", the latest on npm");
    }
})();
' "$npm_cli" """


def dist_tag(version: str) -> str:
    return PRERELEASE_TAG if "-" in version.split("+")[0] else RELEASE_TAG


def refuse_build_metadata(version: str) -> None:
    if "+" in version:
        console.error(
            f"{version} has + build metadata, which npm drops: two builds would collide on one "
            "npm version. Pass a version without it.",
            markup=False,
        )
        raise typer.Exit(1)


def refuse_release_on_pull_request(version: str) -> None:
    if dist_tag(version) == RELEASE_TAG and bake_settings.github_event_name == PULL_REQUEST_EVENT:
        console.error(
            f"{version} would publish under {RELEASE_TAG} from a {PULL_REQUEST_EVENT} run, which "
            "would move what users install by default. Publish a prerelease version instead.",
            markup=False,
        )
        raise typer.Exit(1)


def require_npm_cli(ctx: "Context") -> None:
    # through the shell: on Windows npm is a script, which only a shell starts
    result = ctx.run("npm --version", capture_output=True, stream=False, dry_run=False)
    found = (result.stdout or "").strip()
    try:
        parsed = tuple(int(part) for part in found.split("-")[0].split("."))
    except ValueError:
        parsed = ()
    if parsed < MIN_NPM_CLI:
        console.error(
            f"npm {found or '(no version)'} is older than {MIN_NPM_CLI_TEXT}, which trusted "
            "publishing needs. Install node from mise (`mise install`) so npm comes with it.",
            markup=False,
        )
        raise typer.Exit(1)
    console.success(f"npm {found} (>= {MIN_NPM_CLI_TEXT})", markup=False)


def tarball_spec(tarball: Path) -> tuple[str, str]:
    with tarfile.open(tarball) as tar:
        try:
            member = tar.extractfile("package/package.json")
        except KeyError:
            member = None
        if member is None:
            console.error(f"{tarball} has no package/package.json.", markup=False)
            raise typer.Exit(1)
        manifest = json.loads(member.read())
    return manifest["name"], manifest["version"]


def package_at(tarball: Path, version: str) -> str:
    name, packed = tarball_spec(tarball)
    if packed != version:
        console.error(f"{tarball.name} holds {name}@{packed}, not version {version}.", markup=False)
        raise typer.Exit(1)
    return name


def stage_tarballs(phases: Sequence[Sequence[Path]], version: str) -> list[list[Path]]:
    staged: list[list[Path]] = []
    for number, phase in enumerate(phases, 1):
        if not phase:
            console.error(
                f"Publish phase {number} of {len(phases)} holds no tarball, so npm would miss its "
                "packages. Return at least one per phase from _npm_publish_phases.",
                markup=False,
            )
            raise typer.Exit(1)
        folder = Path(NPM_DIR, f"{number:02}")
        staged.append([])
        for tarball in phase:
            package_at(tarball, version)
            folder.mkdir(parents=True, exist_ok=True)
            staged[-1].append(Path(shutil.copy2(tarball, folder)))
    return staged


def clear_staged(ctx: "Context") -> None:
    remove_tree(NPM_DIR, dry_run=ctx.dry_run)


def check_tarballs(ctx: "Context", tarballs: Sequence[Path], *, latest_on: str = "") -> None:
    if tarballs:
        paths = [tarball.resolve().as_posix() for tarball in tarballs]
        ctx.run(CHECK_TARBALLS + shlex.join([latest_on, *paths]), echo=False)


def publish_args(tarball: str, tag: str, npm_args: Sequence[str]) -> list[str]:
    return ["npm", "publish", tarball, "--tag", tag, *npm_args, "--ignore-scripts"]


def npm_retry() -> Retry:
    return Retry(NPM_RETRY_SECONDS, NPM_RETRY_LIMIT_SECONDS)


@dataclass
class PhaseReport:
    uploaded: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    planned: list[str] = field(default_factory=list)

    def summary(self) -> str:
        if self.planned:
            return f"{len(self.planned)} to publish, dry run"
        return f"{len(self.uploaded)} uploaded, {len(self.skipped)} skipped"


class NpmPublisher(Publisher):
    valid_registries: tuple[str, ...] = get_args(NpmRegistry)
    version_format: ClassVar["zerv.OutputFormat"] = "semver"
    needs_version: ClassVar[bool] = True
    already_exists_message: ClassVar[str | None] = ALREADY_EXISTS
    still_held_message: ClassVar[str | None] = STILL_HELD
    _phases_retry: Retry | None = None

    # publish_script and _publish_tarball set both variables for each tarball
    @property
    def publish_command(self) -> str:
        return " ".join(publish_args('"$tarball"', '"$tag"', NPM_ARGS))

    # npm runs beside dist/, since it reads .npmrc and package.json from its working folder
    def publish_script(self, publish: str) -> str:
        at_limit = (
            f'"could not confirm in {NPM_RETRY_LIMIT_SECONDS // 60} minutes that npm serves $spec. '
            f'Rerun this job once npm serves it. "{shlex.quote(NPM_REVIEW_ADVICE)}'
        )
        return f"""\
fail() {{ echo "::error::$1"; exit 1; }}
npm_version=$(npm --version)
if ! printf '%s\\n' {MIN_NPM_CLI_TEXT} "$npm_version" | sort -V -C; then
    fail "npm $npm_version is older than {MIN_NPM_CLI_TEXT}; trusted publishing needs it"
fi
shopt -s nullglob
phases=(./{NPM_DIR}/*/)
[ "${{#phases[@]}}" -gt 0 ] || fail "build packed no tarball in {NPM_DIR}/"
{CHECK_TARBALLS}{NPM_REGISTRY} ./{NPM_DIR}/*/*.tgz
view_log=$RUNNER_TEMP/view.log
npm_serves() {{
    local answer error code=0
    answer=$(timeout -k 5 {NPM_LOOKUP_LIMIT_SECONDS} npm view "$1" version --prefer-online \\
        {NPM_LOOKUP_ARGS} --registry {NPM_REGISTRY} 2> "$view_log") || code=$?
    [ "$code" -lt 124 ] ||
        echo "npm view $1 gave no answer in {NPM_LOOKUP_LIMIT_SECONDS}s" >> "$view_log"
    # a version npm does not serve yet is the one error to expect here
    if grep -qF {NOT_FOUND} "$view_log"; then return 1; fi
    error=$(cat "$view_log")
    if [ -n "$error" ] && [ "$error" != "$shown_error" ]; then echo "$error" >&2; fi
    shown_error=${{error:-$shown_error}}
    [ "$code" -eq 0 ] && [ -n "$answer" ]
}}
specs=()
shown_error=""
waiting_for=""
waited=0
for phase in "${{phases[@]}}"; do
    waits_since=$(($(date +%s) - waited))
    # a package needs those of the phase before, which npm serves minutes after their upload
    for spec in "${{specs[@]}}"; do
        while true; do
            waited=$(($(date +%s) - waits_since))
            [ "$waited" -lt {NPM_RETRY_LIMIT_SECONDS} ] || fail {at_limit}
            if npm_serves "$spec"; then break; fi
            [ "$waiting_for" = "$spec" ] || echo "waiting for npm to serve $spec"
            waiting_for=$spec
            sleep {NPM_RETRY_SECONDS}
        done
    done
    waited=$(($(date +%s) - waits_since))
    specs=()
    for tarball in "$phase"*.tgz; do
        manifest=$(tar -xzOf "$tarball" package/package.json)
        version=$(jq -r .version <<< "$manifest")
        specs+=("$(jq -r .name <<< "$manifest")@$version")
        tag={RELEASE_TAG}
        if [[ "$version" == *-* ]]; then tag={PRERELEASE_TAG}; fi
        if [ "$tag $GITHUB_EVENT_NAME" = "{RELEASE_TAG} {PULL_REQUEST_EVENT}" ]; then
            fail "$version would publish under $tag from a {PULL_REQUEST_EVENT} run"
        fi
{textwrap.indent(publish, " " * 8)}
    done
done"""

    # never run: NodeLibSpace uploads through publish_phases
    def _upload_command(self, *, check: bool) -> str:
        _ = check
        return self.publish_command

    def _token_env(self, token: str) -> dict[str, str]:  # pragma: no cover
        return {"NODE_AUTH_TOKEN": token}

    def _is_already_exists_error(
        self, result: subprocess.CompletedProcess[str]
    ) -> bool:  # pragma: no cover
        _ = result
        return False

    def _is_auth_failure(
        self, result: subprocess.CompletedProcess[str]
    ) -> bool:  # pragma: no cover
        return result.returncode != 0 and any(
            code in result.stderr for code in ("E401", "E403", "ENEEDAUTH")
        )

    def has_version(self, ctx: "Context", name: str, version: str, npm_args: Sequence[str]) -> bool:
        result = ctx.run(
            ["npm", "view", f"{name}@{version}", "version", "--prefer-online", *npm_args],
            check=False,
            capture_output=True,
            stream=False,
            echo=False,
        )
        if result.returncode == 0:
            # an unknown version of a known package answers nothing, exit 0
            return (result.stdout or "").strip() == version
        stderr = (result.stderr or "").strip()
        if NOT_FOUND in stderr:
            return False
        console.error(
            f"Looking up {name}@{version} on {self.registry} failed, so whether to upload it is "
            "unknown",
            cause=stderr or f"npm view exited {result.returncode}",
        )
        raise typer.Exit(1)

    def publish_phases(
        self,
        ctx: "Context",
        phases: Sequence[Sequence[Path]],
        version: str,
        npm_args: Sequence[str],
        *,
        retry: Retry | None = None,
        dry_run: bool = False,
    ) -> PhaseReport:
        uploads_to_npm = self.registry == NPM and not dry_run
        if uploads_to_npm:
            refuse_release_on_pull_request(version)
        check_tarballs(
            ctx,
            [tarball for phase in phases for tarball in phase],
            latest_on=NPM_REGISTRY if uploads_to_npm else "",
        )
        report = PhaseReport()
        self._phases_retry = retry or npm_retry()
        try:
            for index, phase in enumerate(phases):
                names = [
                    self._publish_tarball(ctx, tarball, version, npm_args, report, dry_run=dry_run)
                    for tarball in phase
                ]
                if not dry_run and index < len(phases) - 1:
                    # no retry passed: an override of the wait may not take one
                    self.wait_until_served(ctx, names, version, npm_args)
        finally:
            self._phases_retry = None
        return report

    def _publish_tarball(
        self,
        ctx: "Context",
        tarball: Path,
        version: str,
        npm_args: Sequence[str],
        report: PhaseReport,
        *,
        dry_run: bool,
    ) -> str:
        name = package_at(tarball, version)
        spec = f"{name}@{version}"
        tag = dist_tag(version)
        # without ./ or an absolute path npm reads a tarball path as a GitHub shorthand
        variables = {"tarball": tarball.resolve().as_posix(), "tag": tag}
        # a rehearsal has Verdaccio's arguments, which publish_command cannot know
        command = (
            self.publish_command
            if self.registry == NPM
            else shlex.join(publish_args(*variables.values(), npm_args))
        )
        if dry_run:
            console.info(f"Would publish {spec} under {tag}", markup=False)
            console.text(f"  {string.Template(command).safe_substitute(variables)}")
            report.planned.append(spec)
            return name
        if not self.has_version(ctx, name, version, npm_args):
            result = ctx.run(command, env=variables, check=False, capture_output=True, stream=True)
            if result.returncode == 0:
                console.success(f"Uploaded {spec} under {tag}", markup=False)
                report.uploaded.append(spec)
                return name
            if STILL_HELD in (result.stderr or ""):
                console.skip(f"Skipped {spec}: npm holds it from an earlier run", markup=False)
                report.skipped.append(spec)
                return name
            # a re-run inside npm's publish lag sees the version missing, then npm refuses it
            if not self.has_version(ctx, name, version, npm_args):
                console.error(f"Publishing {spec} to {self.registry} failed.", markup=False)
                raise typer.Exit(1)
        console.skip(f"Skipped {spec}: already on {self.registry}", markup=False)
        report.skipped.append(spec)
        return name

    def wait_until_served(
        self,
        ctx: "Context",
        names: Sequence[str],
        version: str,
        npm_args: Sequence[str],
        *,
        retry: Retry | None = None,
    ) -> None:
        retry = retry or self._phases_retry or npm_retry()
        console.info(
            f"Waiting for {len(names)} packages at {version} to show on {self.registry}",
            markup=False,
        )
        with retry.waiting():
            missing = self._unserved(ctx, names, version, npm_args)
            while missing and retry.again(
                f"{len(missing)} not served yet, checking again in {retry.seconds}s"
            ):
                missing = self._unserved(ctx, missing, version, npm_args)
        if missing:
            console.error(
                f"{', '.join(missing)} at {version} not served after {retry.waited:.0f}s of "
                "waiting, summed over the deploy, so the next phase is not published. Re-run the "
                "job once npm serves them.",
                markup=False,
            )
            if self.registry == NPM:
                console.details(NPM_REVIEW_ADVICE)
            raise typer.Exit(1)

    def _unserved(
        self, ctx: "Context", names: Sequence[str], version: str, npm_args: Sequence[str]
    ) -> list[str]:
        return [name for name in names if not self.has_version(ctx, name, version, npm_args)]


__all__ = [
    "LOCAL_NPM",
    "MIN_NPM_CLI_TEXT",
    "NPM",
    "NPM_ARGS",
    "NPM_DIR",
    "PULL_REQUEST_EVENT",
    "NpmPublisher",
    "NpmRegistry",
    "PhaseReport",
    "clear_staged",
    "dist_tag",
    "npm_retry",
    "refuse_build_metadata",
    "require_npm_cli",
    "stage_tarballs",
]
