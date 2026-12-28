[![tests](https://img.shields.io/github/actions/workflow/status/wislertt/bakefile/cd.yml?branch=main&label=tests&logo=github)](https://github.com/wislertt/bakefile/actions/workflows/cd.yml)
[![release](https://img.shields.io/github/actions/workflow/status/wislertt/bakefile/cd.yml?branch=main&label=release&logo=github)](https://github.com/wislertt/bakefile/actions/workflows/cd.yml)
[![quality-gate-status](https://sonarcloud.io/api/project_badges/measure?project=wislertt_bakefile&metric=alert_status)](https://sonarcloud.io/summary/new_code?id=wislertt_bakefile)
[![security-rating](https://sonarcloud.io/api/project_badges/measure?project=wislertt_bakefile&metric=security_rating)](https://sonarcloud.io/summary/new_code?id=wislertt_bakefile)
[![vulnerabilities](https://sonarcloud.io/api/project_badges/measure?project=wislertt_bakefile&metric=vulnerabilities)](https://sonarcloud.io/summary/new_code?id=wislertt_bakefile)
[![codecov](https://codecov.io/gh/wislertt/bakefile/graph/badge.svg?token=G0ZRDBGAJB)](https://codecov.io/gh/wislertt/bakefile)
[![ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json&color=green)](https://github.com/astral-sh/ruff)
[![ty](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ty/main/assets/badge/v0.json&color=green)](https://github.com/astral-sh/ty)
[![pypi](https://img.shields.io/pypi/v/bakefile.svg?color=blue)](https://pypi.python.org/pypi/bakefile)
[![status](https://img.shields.io/pypi/status/bakefile)](https://pypi.python.org/pypi/bakefile)
[![license](https://img.shields.io/pypi/l/bakefile)](https://pypi.python.org/pypi/bakefile)
[![downloads](https://static.pepy.tech/personalized-badge/bakefile?period=total&units=international_system&left_color=grey&right_color=blue&left_text=pypi%20downloads)](https://pepy.tech/projects/bakefile)
[![python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13%20%7C%203.14%20%7C%203.15-blue?logo=python)](https://github.com/wislertt/bakefile/)

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://cdn.jsdelivr.net/gh/wislertt/bakefile@main/docs/site/img/brand/bakefile-lockup-dark.svg">
    <img src="https://cdn.jsdelivr.net/gh/wislertt/bakefile@main/docs/site/img/brand/bakefile-lockup.svg" width="300" alt="bakefile logo">
  </picture>
</p>

# bakefile

An OOP task runner. Write tasks once, reuse everywhere. Like a Makefile, but reusable and in Python.

Documentation: **[bakefile.wisl.dev](https://bakefile.wisl.dev)**

<p align="center">
  <img src="https://cdn.jsdelivr.net/gh/wislertt/bakefile@main/docs/site/img/preview/demo-app/bakefile-preview.gif" width="720" alt="Define tasks as Python methods, list them, and run them with bake">
</p>

## Why bakefile?

- **Reusable** - Makefile and Justfile work well, but reusing tasks across projects is hard. bakefile makes tasks Python class methods, so you inherit and share them like any other code.
- **Python** - Write Python instead of a DSL. Real language features, type checking with ruff and ty, and the rest of Python's tooling. `ctx.run()` still handles normal CLI commands through subprocess.
- **Language-agnostic** - Tasks are Python, but the commands they run can target any language (Go, Rust, JS, etc.).

Tasks are class methods you inherit, override, and compose, so reusable task libraries ([bakelib Spaces](https://bakefile.wisl.dev/bakelib/spaces)) just work. bakefile is new, built on modern typed Python (Typer + Pydantic). **Production-proven:** I run it daily at my company.

See how bakefile compares to Make, Just, Task, mise, and Invoke in [Why bakefile](https://bakefile.wisl.dev/getting-started/why-bakefile).

## Installation

Install [mise](https://mise.jdx.dev/installing-mise.html), then let it install bakefile. `uv` is in the command because mise needs it to install bakefile:

```bash
mise use -g uv 'pipx:bakefile[extras=locked]'
```

Or with uv alone:

```bash
uv tool install "bakefile[locked]"
```

To give every contributor `bake` from a fresh clone, list bakefile in the repo's own mise config: see [Install bakefile](https://bakefile.wisl.dev/getting-started/installation).

## Quick Start

```python
from bake import Bakebook, command, console


class MyBakebook(Bakebook):
    @command()
    def build(self) -> None:
        console.echo("Building...")
        self.ctx.run("cargo build")


bakebook = MyBakebook()
```

```bash
bake build
```

`bake` finds the nearest `bakefile.py` walking up from the current directory, so `bake build` works from any subfolder of the project. Commands always run in the `bakefile.py`'s directory.

For commands you want everywhere (dotfiles, personal utilities), create a Global `bakefile.py` in `~/.config/bake/` with `bakefile -g init`, or symlink a dotfiles repo there. `bake <command>` falls back to it outside any project, and `bake -g <command>` uses it from anywhere. See [Finding bakefile.py](https://bakefile.wisl.dev/usage/finding-bakefile).

Generate a bakefile with `bakefile init`, or start from the [simple example](https://bakefile.wisl.dev/examples/simple). Full walkthrough in the [quickstart](https://bakefile.wisl.dev/getting-started/quickstart).

## Documentation

Full documentation lives at [bakefile.wisl.dev](https://bakefile.wisl.dev):

- [Why bakefile](https://bakefile.wisl.dev/getting-started/why-bakefile) - comparison with Make, Just, Task, mise, and Invoke
- [Concepts](https://bakefile.wisl.dev/concepts/bakebook) - Bakebook, commands, context, PEP 723
- [Usage](https://bakefile.wisl.dev/usage/finding-bakefile) - finding bakefile.py and the Global bakefile.py, [`run()`](https://bakefile.wisl.dev/usage/run) for any Python program, logging, settings
- [CLI reference](https://bakefile.wisl.dev/cli/bake) - `bake` and `bakefile`
- [bakelib](https://bakefile.wisl.dev/bakelib/spaces) - Spaces, [Factories](https://bakefile.wisl.dev/bakelib/factories), environments, cache, secrets, [managed CI workflows](https://bakefile.wisl.dev/bakelib/managed-content#the-zerv-flow), [MetaBakebook](https://bakefile.wisl.dev/bakelib/meta-bakebook) for monorepos
- [Examples](https://bakefile.wisl.dev/examples/simple) and [troubleshooting](https://bakefile.wisl.dev/troubleshooting)

## Development

```bash
git clone https://github.com/wislertt/bakefile.git
cd bakefile

mise trust            # this repo's mise config has settings, so mise asks for trust
mise use -g uv 'pipx:bakefile[extras=locked]'

bake setup-dev        # Install the tools and the project's dependencies
bake check-setup-dev  # Check that the development setup is complete

bake test             # Unit tests (fast)
bake test-integration # Integration tests (slow, real subprocess)
bake lint             # oxfmt, toml-sort, ruff format, ruff check, ty, deptry
bake lint -a          # every tier, as CI runs it: adds the locked-pins guard
```

Plain `bake setup-dev` needs only mise and runs no Homebrew command. On Linux on Arm, install a C compiler too: `complexipy`, one of this repo's lint tools, has no Python 3.15 wheel there, so uv builds it. `bake setup-dev -s` also updates the machine's Homebrew packages, on macOS only for now. `bake setup-dev -f` runs only the project steps, for when the tools are already installed.

The project uses [uv](https://github.com/astral-sh/uv) for dependency management.

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](/CONTRIBUTING.md) for development guidelines, including project structure, testing conventions, and the development workflow.

## Author

Wisaroot Lertthaweedech – [wisl.dev](https://wisl.dev)

## License

Licensed under the Apache License 2.0. See [LICENSE](/LICENSE) for the full text.

The wordmark in `docs/site/img/brand/` uses outlined paths from [Outfit](https://fonts.google.com/specimen/Outfit), licensed under the [SIL Open Font License 1.1](https://openfontlicense.org/open-font-license-official-text/).
