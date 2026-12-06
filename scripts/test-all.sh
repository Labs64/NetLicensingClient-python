#!/usr/bin/env bash
# Run the test suite under every installed uv-managed Python 3.11-3.16.
set -u
cd "$(dirname "$0")/.."
status=0
for v in 3.11 3.12 3.13 3.14 3.15 3.16; do
  if ! uv python find "$v" >/dev/null 2>&1; then
    echo "SKIP $v (not installed)"
    continue
  fi
  if uv run --python "$v" --with-editable ".[dev]" pytest -q; then
    echo "PASS $v"
  else
    echo "FAIL $v"
    status=1
  fi
done
exit $status
