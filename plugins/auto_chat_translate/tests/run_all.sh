#!/usr/bin/env bash
# Usage: bash tests/run_all.sh [PLUGIN_FILE] [EXTERALESS_PY_SDK_DIR] [NAGRAMXF_SDK_DIR]
# PLUGIN_FILE defaults to src/auto_chat_translate.py. Mock tests always run; the
# compat tests run only when the client SDK directories are given.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
PLUG="$(realpath "${1:-$HERE/../src/auto_chat_translate.py}")"
cd "$HERE"
fail=0; LOG="$(mktemp -d)"
for t in mock_plugin_test mock_bio_test mock_exc_test mock_dcallow_test mock_refresh_test; do
  if python3 $t.py "$PLUG" >"$LOG/$t.log" 2>&1 && ! grep -q FAIL "$LOG/$t.log"; then echo "PASS $t"; else echo "FAIL $t"; cat "$LOG/$t.log"; fail=1; fi
done
for t in mock_183_test mock_185_test mock_186_test mock_status_test mock_191_test mock_192_test mock_193_test mock_194_test mock_195_test mock_198_scope_test; do
  out=$(python3 $t.py "$PLUG" 2>&1 | grep -E "ALL PASS|SOME FAIL" | tail -1); echo "$t: $out"; case "$out" in *"ALL PASS"*) ;; *) fail=1;; esac
done
python3 mock_perf_test.py "$PLUG" >/dev/null 2>&1 && echo "PASS mock_perf_test" || { echo "FAIL mock_perf_test"; fail=1; }
python3 mock_heavy_test.py "$PLUG" >/dev/null 2>&1 && echo "PASS mock_heavy_test" || { echo "FAIL mock_heavy_test"; fail=1; }
if [ -n "${2:-}" ]; then r=$(python3 compat_act_test.py "$2" exteraless "$PLUG" 2>/dev/null | grep "FAIL\|RESULT"); echo "$r"; echo "$r" | grep -q "RESULT exteraless PASS" || fail=1; fi
if [ -n "${3:-}" ]; then r=$(python3 compat_act_test.py "$3" NagramXF "$PLUG" 2>/dev/null | grep "FAIL\|RESULT"); echo "$r"; echo "$r" | grep -q "RESULT NagramXF PASS" || fail=1; fi
exit $fail
