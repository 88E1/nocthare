#!/usr/bin/env bash

set -e
set -x

mypy noct
ruff noct tests scripts
black noct tests --check
isort noct tests scripts --check-only
codespell
