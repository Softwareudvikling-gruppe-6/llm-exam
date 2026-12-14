#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
exec python3 -m pytest tests/test_bdd.py -m performance "$@"
