#!/bin/sh -e
set -x

ruff noct tests scripts --fix
black noct tests scripts
isort noct tests scripts
codespell --write-changes
