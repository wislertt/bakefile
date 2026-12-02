# 05: Command options models

Type: grilling

Status: open

## Question

How does a `<Command>Options` pydantic model bind to a typer command's defaults, so the repo's model sets the default and the CLI flag still wins? Where do the models live, how does a child Space extend one when it adds an option, and should `BaseSettings` let env vars set them (for example `SETUP_DEV_OPTIONS__FAST=1`)?
