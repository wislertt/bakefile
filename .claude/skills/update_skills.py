import subprocess
from pathlib import Path

SOURCE = "mattpocock/skills"
SKILLS = ["software-factory"]

REPO_ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    for skill in SKILLS:
        subprocess.run(
            ["npx", "-y", "skills", "add", SOURCE, "--skill", skill, "-a", "claude-code", "-y"],
            cwd=REPO_ROOT,
            check=True,
        )
    # one-time installs: the repo tracks skill files, not a lockfile
    (REPO_ROOT / "skills-lock.json").unlink(missing_ok=True)


if __name__ == "__main__":
    main()
