import re
from collections.abc import Iterable, Iterator

from .action_pins import ACTION

# a job's body sits this far under its key, in a jobs file and in the rendered workflow
JOB_BODY_INDENT = "    "
# the closing quote of a quoted call is in the ref, so the block is everything after the `@`
PINNED_USES = re.compile(
    rf"""(?P<indent> *)(?P<call>(?:- +)?uses: (?P<quote>["']?){ACTION}@)"""
    r"""(?P<ref>[^\s"']+(?P=quote)(?:\s+#.*)?)"""
)
KEY_LINE = re.compile(r"(?P<indent> *)(?P<dash>- +)?(?=[^\s#-])")
# an anchor lets later jobs alias the steps, so their pins are written once
STEPS_KEY = re.compile(r"steps:(?:\s+&[\w-]+)?\s*(?:#.*)?")
# a block's tags stay at column 0, as the engine needs; its text keeps its own indent
BLOCK_TAG_LINE = re.compile(r"\{% (?:end)?editable\b[^%]*%\}$")
TEMPLATE_TAG = re.compile(r"\{%|\{\{-?\s*bakefile\b")


def indent(text: str) -> str:
    return "".join(
        f"{JOB_BODY_INDENT}{line}" if line.strip() and not BLOCK_TAG_LINE.match(line) else line
        for line in text.splitlines(True)
    )


def as_lines(items: Iterable[str]) -> str:
    return "".join(f"{item}\n" for item in items)


def _lines_with_key_flag(job_text: str) -> Iterator[tuple[str, bool]]:
    # flags a key of the job or of a step: a deeper line (an input, a script) only looks like one
    in_steps = False
    dash_column: int | None = None
    step_column: int | None = None
    for line in job_text.splitlines(keepends=True):
        key = KEY_LINE.match(line)
        if key is None:
            yield line, False
            continue
        column, dash = len(key["indent"]), key["dash"]
        if column == 0 and not dash:
            in_steps = STEPS_KEY.fullmatch(line.rstrip()) is not None
            dash_column = step_column = None
            yield line, True
        elif in_steps and dash and dash_column in (None, column):
            dash_column, step_column = column, column + len(dash)
            yield line, True
        else:
            yield line, in_steps and not dash and column == step_column


def pin_blocks(job_name: str, job_text: str, taken: set[str]) -> Iterator[tuple[str, str]]:
    for line, is_key in _lines_with_key_flag(job_text):
        match = PINNED_USES.fullmatch(line.rstrip("\n")) if is_key else None
        if match is None or TEMPLATE_TAG.search(line):
            yield line, ""
            continue
        # the repository is in the name, so a job moved to another one drops the stored pin
        name = re.sub(
            r"[^a-z0-9]+", "_", f"pin_{job_name}_{match['owner']}_{match['repo']}".lower()
        )
        # a repeat takes the next free number: a repository named `<repo>-2` may hold `_2`
        block, number = name, 1
        while block in taken:
            number += 1
            block = f"{name}_{number}"
        taken.add(block)
        yield (
            (
                f"{match['indent']}{match['call']}"
                f"{{% editable {block} %}}{match['ref']}{{% endeditable %}}\n"
            ),
            block,
        )


def with_step_pins(job_name: str, step_text: str, taken: set[str]) -> str:
    # read as the one step of a job, so only the step's own `uses:` gets a block
    lines = pin_blocks(job_name, f"steps:\n{step_text}", taken)
    next(lines)
    return "".join(line for line, _ in lines)
