# PROTOTYPE for ticket 16, throwaway. Run from the repo root:
# uv run python .tracker/active/steering-files/poc/no_editable_comments.py
# With `inline-and-pins` (ticket 20) it removes only the trailing `# (editable)` of an inline
# block and the `# (editable) pin` line above a pin:
# uv run python .tracker/active/steering-files/poc/no_editable_comments.py inline-and-pins
import difflib
import importlib
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "tests/unit/bakelib/managed_content"))

import loguru  # noqa: E402, F401

from bakelib import suppress  # noqa: E402
from bakelib.managed_content import content as content_module  # noqa: E402
from bakelib.managed_content import engine  # noqa: E402
from bakelib.managed_content import testing as testing_module  # noqa: E402
from bakelib.utils import Fetch  # noqa: E402

test_templates = importlib.import_module("test_templates")
SUITE = test_templates.SUITE
ORIGINAL_LOAD = engine.load_templates
MARKER_LINE = re.compile(r"[ \t]*(?:#|//|<!--)[ \t]*\(editable\)[^\n]*\n")
TRAILING_MARKER = re.compile(r"[ \t]+(?:#|//)[ \t]*\(editable\)[ \t]*$", re.MULTILINE)


HOOK_LINE = re.compile(r"[ \t]*\{% hook \w+ %\}\n")
PIN_LINE = re.compile(r"[ \t]*#[ \t]*\(editable\) pin\n")
INLINE_AND_PINS_ONLY = sys.argv[1:] == ["inline-and-pins"]


def strip_comments(text: str, *, at_file_start: bool = True) -> str:
    lines = TRAILING_MARKER.sub("", text).splitlines(keepends=True)
    if INLINE_AND_PINS_ONLY:
        return "".join(line for line in lines if not PIN_LINE.fullmatch(line))
    kept: list[str] = []
    for line in lines:
        if MARKER_LINE.fullmatch(line):
            continue
        # a hook line renders to nothing, so blank lines around it meet
        shown = [k for k in kept if not HOOK_LINE.fullmatch(k)]
        # a removed comment line must not leave two blank lines, or one at the top of the file
        if line == "\n" and (shown[-1:] == ["\n"] or (not shown and at_file_start)):
            continue
        kept.append(line)
    return "".join(kept)


INLINE_OR_PIN = re.compile(r"\(editable\)(?: pin)?$", re.MULTILINE)
ONLY_PATH: list[str] = []


def load_without_comments(managed_files, values):
    # the suite syncs a whole Space, so only the case's own file loses its comments there
    stripped = {
        path: mf
        if mf.detached or (ONLY_PATH and path not in ONLY_PATH)
        else mf._with(edited_text=strip_comments(mf.read_template()))
        for path, mf in managed_files.items()
    }
    return ORIGINAL_LOAD(stripped, values)


def patch(load) -> None:
    for module in (engine, content_module, testing_module):
        module.load_templates = load


def edit_of(block: engine.EditableBlock, kind: str) -> str:
    if block.inline:
        return {"append": block.default + "-poc", "replace": "poc-value", "empty": ""}[kind]
    last = block.default.splitlines()[-1] if block.default else ""
    indent = last[: len(last) - len(last.lstrip())]
    return {
        "append": f"{block.default}{indent}poc-added-line\n",
        "replace": f"{indent}poc-only-line\n",
        "blank": f"{block.default}\n{indent}poc-after-a-blank-line\n",
        "empty": "",
    }[kind]


def kinds_for(block: engine.EditableBlock) -> list[str]:
    kinds = ["append", "replace"] if block.inline else ["append", "replace", "blank"]
    return [*kinds, "empty"] if block.default else kinds


def read_back(template: engine.Template, contents: Mapping[str, str]) -> str | None:
    text = template.render(contents)
    reading = template.read(text)
    if reading is None:
        return "the written file does not read back"
    greedy = template._compile(markers_optional=False, greedy=True).fullmatch(text)
    got = template.changed(reading.editable)
    want = template.changed(contents)
    if got != want:
        moved = sorted(set(got) ^ set(want) | {n for n in got if got[n] != want.get(n)})
        return f"read back into other blocks: {moved}"
    lazy = template._pattern.fullmatch(text)
    if greedy is None or lazy is None or greedy.groupdict() != lazy.groupdict():
        return "reads back, but the split is ambiguous"
    return None


def block_edit_failures(template: engine.Template) -> dict[str, str]:
    failures: dict[str, str] = {}
    if (reason := read_back(template, {})) is not None:
        failures["(defaults)"] = reason
    for name, block in template.blocks.items():
        for kind in kinds_for(block):
            if (reason := read_back(template, {name: edit_of(block, kind)})) is not None:
                failures[f"{name} ({kind})"] = reason
    return failures


def sync(root: Path, path: str, template: engine.Template) -> engine.Plan:
    plan = engine.plan_sync(root, {path: template}, engine.read_lock(root), force=False)
    if not plan.errors:
        engine.apply_plan(root, plan)
        engine.write_lock(root, plan.lock)
    return plan


def write(root: Path, path: str, text: str) -> None:
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text(text)


def all_edits(template: engine.Template) -> dict[str, str]:
    return {name: edit_of(block, "append") for name, block in template.blocks.items()}


def resync_keeps_edits(path: str, new: engine.Template) -> str | None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        sync(root, path, new)
        edits = all_edits(new)
        write(root, path, new.render(edits))
        plan = sync(root, path, new)
        if plan.errors:
            return plan.errors[0]
        if plan.writes:
            return "the resync rewrote the edited file"
        if plan.lock[path].editable != new.changed(edits):
            return "the lock holds other block content than was written"
    return None


def upgrade(path: str, old: engine.Template, new: engine.Template, *, state: str) -> str | None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        sync(root, path, old)
        # only blocks both templates have
        edits = {n: v for n, v in all_edits(old).items() if n in new.blocks}
        if state != "defaults":
            write(root, path, old.render(edits))
        if state == "locked":
            engine.write_lock(root, engine.relock(root, {path: old}, engine.read_lock(root)))
        if state == "no-lock":
            (root / engine.LOCK_FILE).unlink()
        if state == "migrated":
            write(root, path, strip_file(old.header, (root / path).read_text()))
        plan = sync(root, path, new)
        if plan.errors:
            return plan.errors[0]
        want = new.render({} if state == "defaults" else edits)
        if (root / path).read_text() != want:
            kept = engine.read_lock(root)[path].editable
            if took := sorted(n for n, v in kept.items() if "(editable)" in v):
                return f"synced, but the old comment line is now repo text inside block {took}"
            return "block content lost or moved"
        if sync(root, path, new).writes:
            return "a second sync changed the file"
    return None


def strip_file(header: str, text: str) -> str:
    # what a migration would do to a file on disk: the header line stays, the comments go
    first, rest = text.split("\n", 1)
    assert first == header
    blank = rest[: len(rest) - len(rest.lstrip("\n"))]
    return f"{first}\n{blank}" + strip_comments(rest.lstrip("\n"))


def block_lines(template: engine.Template, contents: Mapping[str, str]) -> list[str]:
    out: list[str] = []
    line, previous = 1, ""
    for part in template.parts:
        if isinstance(part, str):
            line += part.count("\n")
            previous = part
            continue
        if isinstance(part, engine.BakefileValue):
            line += part.text.count("\n")
            continue
        text = contents.get(part.name, part.default)
        if part.inline:
            key = previous.rsplit("\n", 1)[-1].strip()
            out.append(f"line {line}, after `{key}` ({part.name})")
        elif not text:
            out.append(f"new lines after line {line - 1} ({part.name}, empty)")
        else:
            end = line + text.count("\n") - 1
            where = f"line {line}" if end == line else f"lines {line}-{end}"
            out.append(f"{where} ({part.name})")
            line = end + 1
    return out


def loss(old: engine.Template, new: engine.Template) -> dict[str, int]:
    rendered = old.render({})
    return {
        "comments": sum("(editable)" in line for line in rendered.splitlines()),
        "blocks": len(new.blocks),
        "empty": sum(not b.inline and not b.default for b in new.blocks.values()),
        "inline": sum(b.inline for b in new.blocks.values()),
        "pins": sum(b.inline and name.startswith("pin_") for name, b in new.blocks.items()),
    }


def oxfmt_changes(case) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        SUITE._sync(case, root)
        before = (root / case.path).read_text().splitlines()
        oxfmt = testing_module._mise_executable("oxfmt")
        subprocess.run([oxfmt, case.path], cwd=root, capture_output=True, check=False)
        after = (root / case.path).read_text().splitlines()
    diff = difflib.unified_diff(before, after, lineterm="", n=0)
    changed = [line for line in diff if line[:1] in "+-@" and line[:3] not in ("+++", "---")]
    return " / ".join(
        repr(line) if line[1:].strip() == "" else line.strip() for line in changed[:4]
    )


def suite_checks(case) -> str | None:
    ONLY_PATH[:] = [case.path]
    with tempfile.TemporaryDirectory() as tmp:
        try:
            SUITE.assert_clean_and_stable(case, Path(tmp))
        except (AssertionError, RuntimeError) as e:
            if "oxfmt --check failed" in str(e):
                return f"oxfmt --check fails on the written file, it wants: {oxfmt_changes(case)}"
            return f"clean and stable: {str(e).strip().splitlines()[0][:160] or type(e).__name__}"
    if case in test_templates.WORKFLOW_CASES:
        with tempfile.TemporaryDirectory() as tmp:
            try:
                SUITE.assert_passes_jactionlint(
                    case, Path(tmp), config_file=test_templates.JACTIONLINT_CONFIG
                )
            except (AssertionError, RuntimeError) as e:
                return f"jactionlint: {str(e).strip()[:400]}"
    return None


def templates_of(case, load):
    with tempfile.TemporaryDirectory() as tmp, SUITE._space_in(case, Path(tmp)) as space:
        managed = space._managed_content(Fetch.NEVER)
        return load({case.path: managed.managed_files[case.path]}, managed.values)[case.path]


def outside_edit_messages(path: str, old: engine.Template, new: engine.Template) -> list[str]:
    out: list[str] = []
    for label, template in (("with comments", old), ("without comments", new)):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sync(root, path, template)
            lines = (root / path).read_text().splitlines(keepends=True)
            # a job name is fixed text in every workflow
            at = next(n for n, line in enumerate(lines) if line.strip().startswith("name:"))
            lines[at] = lines[at].rstrip("\n") + " edited\n"
            write(root, path, "".join(lines))
            plan = sync(root, path, template)
            out.append(
                f"{label}, line {at + 1} changed:\n    {plan.errors[0]}\n    nothing written"
            )
    return out


def main() -> None:
    suppress.all()
    rows: list[tuple[str, dict[str, str]]] = []
    losses: dict[str, dict[str, int]] = {}
    samples: dict[str, tuple[str, engine.Template, engine.Template]] = {}
    for case in SUITE.cases():
        patch(ORIGINAL_LOAD)
        ONLY_PATH.clear()
        old = templates_of(case, ORIGINAL_LOAD)
        failures: dict[str, str] = {}
        try:
            new = templates_of(case, load_without_comments)
        except engine.ManagedContentError as e:
            rows.append((str(case), {"parse": str(e)}))
            continue
        if INLINE_AND_PINS_ONLY:
            assert not INLINE_OR_PIN.search(new.render({})), case
        else:
            assert "(editable)" not in new.render({}), case
        baseline = block_edit_failures(old)
        for what, reason in block_edit_failures(new).items():
            if what not in baseline:
                failures[f"read back, {what}"] = reason
        if (reason := resync_keeps_edits(case.path, new)) is not None:
            failures["resync"] = reason
        for state in ("defaults", "locked", "edited-not-locked", "no-lock", "migrated"):
            if (reason := upgrade(case.path, old, new, state=state)) is not None:
                failures[f"upgrade, {state}"] = reason
        patch(load_without_comments)
        if (reason := suite_checks(case)) is not None:
            failures["suite"] = reason
        rows.append((str(case), failures))
        losses[str(case)] = loss(old, new)
        samples[case.template.rsplit("/", 1)[-1]] = (case.path, old, new)
    patch(ORIGINAL_LOAD)
    report(rows, losses, samples)


def reworded_first_line(path: str, old: engine.Template) -> list[str]:
    first = old.parts[0]
    assert isinstance(first, str)
    header = old.header.replace('edit only the parts marked "editable"', "a new sentence")
    new = replace(old, parts=(header + first.removeprefix(old.header), *old.parts[1:]))
    out: list[str] = []
    for state in ("locked", "edited-not-locked", "no-lock"):
        out.append(
            f"{state}: {upgrade(path, old, new, state=state) or 'syncs, block content kept'}"
        )
    return out


def generic(reason: str) -> str:
    reason = (
        re.sub(r"^\S+: ", "", reason) if reason.startswith((".", "docs/", "AGENTS")) else reason
    )
    if "(editable)" in reason and reason.startswith("expected"):
        return "sync stops at the first old comment line: " + reason.split(";")[0][:150]
    # line numbers differ per Space, the change does not
    return re.sub(r"@@ [^@]+ @@ / ", "", reason)[:260]


def report(rows, losses, samples) -> None:
    print(f"# Results: {len(rows)} template cases\n")
    print("A case is one template as one Space writes it. Columns count failing cases.\n")
    columns = [
        "parse",
        "read back",
        "resync",
        "suite",
        "upgrade, defaults",
        "upgrade, locked",
        "upgrade, edited-not-locked",
        "upgrade, no-lock",
        "upgrade, migrated",
    ]
    by_template: dict[str, list[dict[str, str]]] = defaultdict(list)
    for case, failures in rows:
        by_template[case.split("->")[0].split("@")[0].rsplit("/", 1)[-1]].append(failures)
    print("| Template | Cases | " + " | ".join(columns) + " |")
    print("| --- | --- | " + " | ".join("---" for _ in columns) + " |")
    for template, cases in sorted(by_template.items()):
        counts = [sum(any(k.startswith(c) for k in f) for f in cases) for c in columns]
        print(f"| {template} | {len(cases)} | " + " | ".join(str(n or "") for n in counts) + " |")
    print("\n## Reasons, per template\n")
    for template, cases in sorted(by_template.items()):
        reasons: dict[tuple[str, str], int] = defaultdict(int)
        for failures in cases:
            for what, reason in failures.items():
                reasons[(what, generic(reason))] += 1
        if not reasons:
            continue
        print(f"### {template}\n")
        for (what, reason), count in sorted(reasons.items()):
            print(f"- {what} ({count} of {len(cases)} cases): {reason}")
        print()
    print("## What a reader loses, per case\n")
    print("| Case | Comment lines | Blocks | Empty by default | Inline (of which pins) |")
    print("| --- | --- | --- | --- | --- |")
    for case, _ in rows:
        if n := losses.get(case):
            name = case.split("->")[0].replace("bakelib/", "")
            print(
                f"| {name} | {n['comments']} | {n['blocks']} | {n['empty']} "
                f"| {n['inline']} ({n['pins']}) |"
            )
    path, old, new = samples["lint.yml"]
    ONLY_PATH.clear()
    print("\n## An edit outside a block, lint.yml\n")
    for message in outside_edit_messages(path, old, new):
        print(f"- {message}")
    print("\n## Only the first line reworded, comments kept, lint.yml\n")
    for line in reworded_first_line(path, old):
        print(f"- {line}")
    print("\n## Block lines a new error message could name, lint.yml without comments\n")
    for line in block_lines(new, {}):
        print(f"- {line}")
    print("\n## lint.yml without comments\n")
    print("```yaml")
    print(new.render({}), end="")
    print("```")


if __name__ == "__main__":
    main()
