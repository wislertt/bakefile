#!/usr/bin/env bash
# PROTOTYPE: fails like an import of an unbuilt extension
[ -f .built ] || { echo "ImportError: zerv._native is not built (run maturin develop)"; exit 1; }
