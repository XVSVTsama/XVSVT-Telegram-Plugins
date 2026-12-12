#!/usr/bin/env bash
# Usage: bash tests/run_all.sh [PLUGIN_FILE] [EXTERALESS_PY_SDK_DIR] [NAGRAMXF_SDK_DIR]
# PLUGIN_FILE defaults to src/jump_to_latest.py; compat tests run only when SDK dirs are given.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
PLUG="$(realpath "${1:-$HERE/../src/jump_to_latest.py}")"
cd "$HERE"
fail=0
out=$(python3 mock_jtl_test.py "$PLUG" 2>&1 | tail -1); echo "mock_jtl_test: $out"
case "$out" in *FAIL*|*Traceback*|*Error*) fail=1;; esac
out=$(python3 mock_jtl_export_import_test.py "$PLUG" 2>&1 | tail -1); echo "mock_jtl_export_import_test: $out"
case "$out" in *FAIL*|*Traceback*|*Error*) fail=1;; esac
if [ -n "${2:-}" ]; then r=$(python3 compat_jtl_test.py "$2" exteraless "$PLUG" 2>/dev/null | tail -1); echo "$r"; echo "$r" | grep -q "PASS" || fail=1; fi
if [ -n "${3:-}" ]; then r=$(python3 compat_jtl_test.py "$3" NagramXF "$PLUG" 2>/dev/null | tail -1); echo "$r"; echo "$r" | grep -q "PASS" || fail=1; fi
exit $fail
