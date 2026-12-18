#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
exec npm exec --yes --package=pyright@1.1.407 -- pyright "$@"
