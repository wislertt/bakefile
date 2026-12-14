#!/usr/bin/env bash
# PROTOTYPE: runs each shape. Usage: ./try.sh
BAKE=/Users/wisl/vault/repos/wislertt/bakefile/.venv/bin/bake
cd "$(dirname "$0")"
show() { echo; echo "################ \$ bake $*"; rm -f .built; "$BAKE" "$@"; echo "(exit $?)"; }
show test --plan
show test
show test -s
show test -a
show test --tier integration --plan
show test --tier integration      # build step now in every tier
show test-integration             # alias for the line above
show test-integration --plan
show test-all
show --help
