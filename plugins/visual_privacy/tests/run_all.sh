#!/usr/bin/env bash
# Usage: bash tests/run_all.sh [PLUGIN_FILE] [EXTERALESS_PY_SDK_DIR] [NAGRAMXF_SDK_DIR]
# PLUGIN_FILE defaults to src/visual_privacy.py; compat tests run only when SDK dirs are given.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
PLUG="$(realpath "${1:-$HERE/../src/visual_privacy.py}")"
cd "$HERE"
fail=0
python3 -c "import sys; compile(open(sys.argv[1],encoding='utf-8').read(), sys.argv[1], 'exec')" "$PLUG" && echo "PASS compile" || { echo "FAIL compile"; fail=1; }
out=$(python3 mock_vpp_test.py "$PLUG" 2>&1 | tail -2 | tr '\n' ' '); echo "mock_vpp_test: $out"
case "$out" in *"ALL PASS"*) ;; *) fail=1;; esac
out=$(python3 mock_vpp_export_import_test.py "$PLUG" 2>&1 | tail -2 | tr '\n' ' '); echo "mock_vpp_export_import_test: $out"
case "$out" in *"ALL PASS"*) ;; *) fail=1;; esac
for pair in "${2:-} exteraless" "${3:-} NagramXF"; do
  set -- $pair; [ $# -eq 2 ] || continue
  r=$(python3 compat_vpp_test.py "$1" "$2" "$PLUG" 2>/dev/null | grep "FAIL\|RESULT"); echo "$r"
  echo "$r" | grep -q "RESULT $2 PASS" || fail=1
done
exit $fail
