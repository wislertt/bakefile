from bake import Context


def setup_brew(ctx: Context) -> None:
    ctx.run("brew update")
    ctx.run("brew upgrade --yes")
    ctx.run("brew cleanup")
    ctx.run("brew list")
    ctx.run("brew leaves")
