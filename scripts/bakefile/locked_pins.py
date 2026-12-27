import ast
import re
import tomllib
from pathlib import Path

import tomlkit
import typer
from packaging.version import Version

from bake import Context, console

PYPROJECT_PATH = Path("pyproject.toml")
UV_LOCK_PATH = Path("uv.lock")
TOOL_PINS_PATH = Path("src/bake/manage/tool_pins.py")

_REQUIREMENT_NAME_PATTERN = re.compile(r"^\s*[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?")
_HOLD_PATTERN = re.compile(r"#\s*hold\b")


def _held_locked_names(locked_array_text: str) -> set[str]:
    # tomlkit drops trailing comments from item trivia, so detect holds from rendered text
    held: set[str] = set()
    for line in locked_array_text.splitlines():
        if '"' not in line or not _HOLD_PATTERN.search(line):
            continue
        requirement = line.split("#", 1)[0].strip().rstrip(",").strip().strip('"')
        if requirement:
            held.add(_normalize_name(_split_requirement(requirement)[0]))
    return held


def _normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _split_requirement(requirement: str) -> tuple[str, str, str | None]:
    name_and_spec, _, marker = requirement.partition(";")
    name_and_spec = name_and_spec.strip()
    match = _REQUIREMENT_NAME_PATTERN.match(name_and_spec)
    if match is None:
        raise ValueError(f"Cannot parse requirement: {requirement!r}")
    name = match.group(0)
    return name, name_and_spec[match.end() :].strip(), marker.strip() or None


def parse_lock_versions(lock_text: str) -> dict[str, set[str]]:
    lock = tomllib.loads(lock_text)
    versions: dict[str, set[str]] = {}
    for package in lock.get("package", []):
        if "version" in package:
            versions.setdefault(_normalize_name(package["name"]), set()).add(package["version"])
    return versions


def _lock_version(lock_map: dict[str, set[str]], name: str) -> str:
    versions = lock_map.get(_normalize_name(name))
    if not versions:
        raise ValueError(f"{name} not found in uv.lock")
    if len(versions) > 1:
        detail = ", ".join(sorted(versions))
        raise ValueError(f"{name} has multiple versions in uv.lock: {detail}")
    return next(iter(versions))


def relax_locked_pins(pyproject_text: str) -> tuple[str, list[str]]:
    # lift pins to base floors so `uv lock --upgrade` can move every dependency
    doc = tomlkit.parse(pyproject_text)
    base = doc["project"]["dependencies"]
    locked = doc["project"]["optional-dependencies"]["locked"]

    held = _held_locked_names(tomlkit.dumps(locked))
    base_entries = {_normalize_name(_split_requirement(item)[0]): str(item) for item in base}

    relaxed: list[str] = []
    for i, item in enumerate(locked):
        name = _normalize_name(_split_requirement(item)[0])
        if name in held or name not in base_entries:
            continue
        if str(item) != base_entries[name]:
            locked[i] = base_entries[name]
            relaxed.append(name)

    return tomlkit.dumps(doc), relaxed


def locked_pin_specs(pyproject_text: str) -> dict[str, str]:
    locked = tomlkit.parse(pyproject_text)["project"]["optional-dependencies"]["locked"]
    return {
        _normalize_name(_split_requirement(item)[0]): _split_requirement(item)[1] for item in locked
    }


def rewrite_locked_pins(
    lock_map: dict[str, set[str]], pyproject_text: str
) -> tuple[str, list[str]]:
    doc = tomlkit.parse(pyproject_text)
    base = doc["project"]["dependencies"]
    locked = doc["project"]["optional-dependencies"]["locked"]
    changes: list[str] = []

    held = _held_locked_names(tomlkit.dumps(locked))
    locked_names = {_normalize_name(_split_requirement(item)[0]) for item in locked}
    for item in base:
        name = _normalize_name(_split_requirement(item)[0])
        if name not in locked_names:
            raise ValueError(f"base dependency {name} missing from [locked] extra")

    for i, item in enumerate(locked):
        name, _, marker = _split_requirement(item)
        if _normalize_name(name) in held:
            continue
        version = _lock_version(lock_map, name)
        new_item = f"{name}=={version}" + (f"; {marker}" if marker else "")
        if new_item != item:
            changes.append(f"[locked] {name}: {item} -> {new_item}")
        locked[i] = new_item

    for i, item in enumerate(base):
        name, spec, marker = _split_requirement(item)
        if not spec.startswith(">=") or "," in spec or "<" in spec:
            raise ValueError(f"unsupported base constraint for {name}: {spec!r}")
        floor = Version(spec[2:])
        version = Version(_lock_version(lock_map, name))
        if version < floor:
            new_item = f"{name}>={version}" + (f"; {marker}" if marker else "")
            base[i] = new_item
            changes.append(f"[dependencies] {name}: floor {floor} -> {version}")

    return tomlkit.dumps(doc), changes


def guard_invariants(lock_map: dict[str, set[str]], pyproject_text: str) -> list[str]:
    doc = tomlkit.parse(pyproject_text)
    base = list(doc["project"]["dependencies"])
    locked = list(doc["project"]["optional-dependencies"]["locked"])
    violations: list[str] = []

    locked_specs: dict[str, str] = {}
    for item in locked:
        name, spec, _ = _split_requirement(item)
        norm = _normalize_name(name)
        if norm in locked_specs:
            violations.append(f"duplicate [locked] entry: {name}")
            continue
        locked_specs[norm] = spec
        if not spec.startswith("==") or "," in spec:
            violations.append(f"[locked] entry is not an exact pin: {item}")

    for item in base:
        name, spec, _ = _split_requirement(item)
        norm = _normalize_name(name)
        if norm not in locked_specs:
            violations.append(f"base dependency {name} missing from [locked]")
            continue
        if not spec.startswith(">=") or "," in spec or "<" in spec:
            violations.append(f"unsupported base constraint for {name}: {spec!r}")
            continue

        versions = lock_map.get(norm)
        if not versions:
            violations.append(f"{name} not found in uv.lock")
            continue
        if len(versions) > 1:
            detail = ", ".join(sorted(versions))
            violations.append(f"{name} has multiple versions in uv.lock: {detail}")
            continue
        lock_version = Version(next(iter(versions)))
        floor = Version(spec[2:])

        if (
            norm in locked_specs
            and locked_specs[norm].startswith("==")
            and "," not in locked_specs[norm]
        ):
            pin = Version(locked_specs[norm][2:])
            if pin < floor:
                violations.append(f"pin {pin} < floor {floor} for {name}")
            if pin != lock_version:
                violations.append(
                    f"pin {pin} != uv.lock version {lock_version} for {name}, run bake update"
                )
        if lock_version < floor:
            violations.append(f"uv.lock version {lock_version} < floor {floor} for {name}")

    base_names = {_normalize_name(_split_requirement(item)[0]) for item in base}
    for item in locked:
        name, spec, _ = _split_requirement(item)
        if _normalize_name(name) in base_names or not spec.startswith("==") or "," in spec:
            continue
        try:
            lock_version = Version(_lock_version(lock_map, name))
        except ValueError as e:
            violations.append(str(e))
            continue
        if Version(spec[2:]) != lock_version:
            violations.append(
                f"pin {spec[2:]} != uv.lock version {lock_version} for {name}, run bake update"
            )

    return violations


def tool_pin_versions(tool_pins_text: str) -> dict[str, str]:
    for node in ast.parse(tool_pins_text).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "TOOL_PINS" for target in node.targets
        ):
            return ast.literal_eval(node.value)
    raise ValueError("TOOL_PINS not found")


def rewrite_tool_pins(lock_map: dict[str, set[str]], tool_pins_text: str) -> tuple[str, list[str]]:
    changes: list[str] = []
    for name, pin in tool_pin_versions(tool_pins_text).items():
        version = _lock_version(lock_map, name)
        if version == pin:
            continue
        tool_pins_text = tool_pins_text.replace(f'"{name}": "{pin}"', f'"{name}": "{version}"', 1)
        changes.append(f"[tool pins] {name}: {pin} -> {version}")
    return tool_pins_text, changes


def guard_tool_pins(lock_map: dict[str, set[str]], tool_pins_text: str) -> list[str]:
    violations: list[str] = []
    for name, pin in tool_pin_versions(tool_pins_text).items():
        try:
            version = _lock_version(lock_map, name)
        except ValueError as e:
            violations.append(str(e))
            continue
        if version != pin:
            violations.append(
                f"tool pin {name} {pin} != uv.lock version {version}, run bake update"
            )
    return violations


def update_locked_pins(ctx: Context) -> None:
    original_text = PYPROJECT_PATH.read_text()
    # exact pins cap their own upgrade, so relax them before `uv lock --upgrade`
    relaxed_text, relaxed = relax_locked_pins(original_text)
    if relaxed:
        console.info(f"Relaxed {len(relaxed)} [locked] pins to base floors", markup=False)
    if relaxed and not ctx.dry_run:
        PYPROJECT_PATH.write_text(relaxed_text)

    ctx.run("uv lock --upgrade")

    lock_map = parse_lock_versions(UV_LOCK_PATH.read_text())
    _update_tool_pins(ctx, lock_map)
    new_text, _changes = rewrite_locked_pins(lock_map, PYPROJECT_PATH.read_text())
    before = locked_pin_specs(original_text)
    after = locked_pin_specs(new_text)
    for name in sorted(after):
        if before.get(name) != after[name]:
            console.info(f"[locked] {name}: {before.get(name)} -> {after[name]}", markup=False)
    if new_text == PYPROJECT_PATH.read_text():
        return
    if ctx.dry_run:
        console.info(f"Would update {PYPROJECT_PATH} (dry run)")
        return
    PYPROJECT_PATH.write_text(new_text)
    console.success(f"Updated {PYPROJECT_PATH}")
    # uv.lock recorded the relaxed floors; re-lock so it records the exact pins
    ctx.run("uv lock")


def _update_tool_pins(ctx: Context, lock_map: dict[str, set[str]]) -> None:
    new_text, changes = rewrite_tool_pins(lock_map, TOOL_PINS_PATH.read_text())
    for change in changes:
        console.info(change, markup=False)
    if changes and not ctx.dry_run:
        TOOL_PINS_PATH.write_text(new_text)


def guard_locked_pins() -> None:
    lock_map = parse_lock_versions(UV_LOCK_PATH.read_text())
    violations = [
        *guard_invariants(lock_map, PYPROJECT_PATH.read_text()),
        *guard_tool_pins(lock_map, TOOL_PINS_PATH.read_text()),
    ]
    if not violations:
        console.success(
            "[locked] pins and tool pins consistent with base floors and uv.lock", markup=False
        )
        return
    for violation in violations:
        console.error(violation)
    raise typer.Exit(1)
