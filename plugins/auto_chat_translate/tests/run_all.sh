#!/usr/bin/env bash
# Usage: bash tests/run_all.sh [PLUGIN_FILE] [EXTERALESS_PY_SDK_DIR] [NAGRAMXF_SDK_DIR]
# PLUGIN_FILE defaults to src/auto_chat_translate.py. Mock tests always run; the
# compat tests run only when the client SDK directories are given.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
PLUG="$(realpath "${1:-$HERE/../src/auto_chat_translate.py}")"
cd "$HERE"
fail=0; LOG="$(mktemp -d)"
for t in mock_act_plugin_test mock_act_bio_test mock_act_exception_hint_test mock_act_dc_allow_test mock_act_refresh_test; do
  if python3 $t.py "$PLUG" >"$LOG/$t.log" 2>&1 && ! grep -q FAIL "$LOG/$t.log"; then echo "PASS $t"; else echo "FAIL $t"; cat "$LOG/$t.log"; fail=1; fi
done
for t in mock_act_settings_cache_test mock_act_unload_limits_test mock_act_log_privacy_test mock_act_status_test mock_act_data_validation_test mock_act_channel_comments_test mock_act_bio_inline_test mock_act_exception_search_test mock_act_source_checks_test mock_act_scope_layers_test mock_act_export_import_test; do
  out=$(python3 $t.py "$PLUG" 2>&1 | grep -E "ALL PASS|SOME FAIL" | tail -1); echo "$t: $out"; case "$out" in *"ALL PASS"*) ;; *) fail=1;; esac
done
python3 mock_act_perf_test.py "$PLUG" >/dev/null 2>&1 && echo "PASS mock_act_perf_test" || { echo "FAIL mock_act_perf_test"; fail=1; }
python3 mock_act_settings_bench_test.py "$PLUG" >/dev/null 2>&1 && echo "PASS mock_act_settings_bench_test" || { echo "FAIL mock_act_settings_bench_test"; fail=1; }
if [ -n "${2:-}" ]; then r=$(python3 compat_act_test.py "$2" exteraless "$PLUG" 2>/dev/null | grep "FAIL\|RESULT"); echo "$r"; echo "$r" | grep -q "RESULT exteraless PASS" || fail=1; fi
if [ -n "${3:-}" ]; then r=$(python3 compat_act_test.py "$3" NagramXF "$PLUG" 2>/dev/null | grep "FAIL\|RESULT"); echo "$r"; echo "$r" | grep -q "RESULT NagramXF PASS" || fail=1; fi
exit $fail
