#!/usr/bin/env bash
# PROTOTYPE: prints test-runner-like output. Usage: fake.sh "<runner>" [--cov] test...
runner=$1; shift; cov=0; [ "$1" = --cov ] && cov=1 && shift
sleep 0.5; echo "== $runner: collected $# items =="
for t in "$@"; do echo "$t PASSED"; done
[ $cov = 1 ] && printf '%s\n' "---- coverage ----" "Name           Stmts  Miss  Cover" "src/zerv.py      120     6    95%"
echo "== $# passed in 0.5s =="
