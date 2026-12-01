from bake import Context


def setup_brew(ctx: Context) -> None:
    ctx.run("brew update")
    # a cask upgrade may run sudo, which needs the terminal to ask for the password
    ctx.run("brew upgrade --yes", interactive=True)
    ctx.run("brew cleanup")
    ctx.run("brew list")
    ctx.run("brew leaves")
