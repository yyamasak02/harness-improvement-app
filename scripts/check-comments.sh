#!/usr/bin/env bash
set -uo pipefail
exec python3 -I "$(cd "$(dirname "$0")" && pwd)/comment_scan.py" "$@"
