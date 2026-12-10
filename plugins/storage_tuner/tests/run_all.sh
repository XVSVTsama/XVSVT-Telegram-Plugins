#!/usr/bin/env bash
# Usage: bash tests/run_all.sh [PLUGIN_FILE] [EXTERALESS_PY_SDK_DIR] [NAGRAMXF_SDK_DIR]
# PLUGIN_FILE defaults to dist/storage_tuner.plugin, built from src/ first (the source is split into parts).
# Compat tests run only when SDK dirs are given.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
if [ -z "${1:-}" ]; then
  python3 "$HERE/../../../tools/build_all.py" >/dev/null || { echo "FAIL build"; exit 1; }
fi
PLUG="$(realpath "${1:-$HERE/../../../dist/storage_tuner.plugin}")"
cd "$HERE"
fail=0
python3 -c "import sys; compile(open(sys.argv[1],encoding='utf-8').read(), sys.argv[1], 'exec')" "$PLUG" && echo "PASS compile" || { echo "FAIL compile"; fail=1; }
out=$(python3 mock_stg_test.py "$PLUG" 2>&1 | tail -2 | tr '\n' ' '); echo "mock_stg_test: $out"
case "$out" in *"ALL PASS"*) ;; *) fail=1;; esac
python3 -c "import ast,sys; t=ast.parse(open(sys.argv[1],encoding='utf-8').read()); v=[ast.literal_eval(n.value) for n in t.body if isinstance(n,ast.Assign) and getattr(n.targets[0],'id','')=='__permissions__']; sys.exit(0 if v==[['files','messages.read','hooks']] else 1)" "$PLUG" && echo "PASS declared permissions" || { echo "FAIL declared permissions"; fail=1; }
for bad in NaConfig NekoConfig ExteraConfig; do grep -q "$bad" "$PLUG" && { echo "FAIL forbidden string $bad"; fail=1; }; done
for pair in "${2:-} exteraless" "${3:-} NagramXF"; do
  set -- $pair; [ $# -eq 2 ] || continue
  r=$(python3 compat_stg_test.py "$1" "$2" "$PLUG" 2>/dev/null | grep "FAIL\|RESULT"); echo "$r"
  echo "$r" | grep -q "RESULT $2 PASS" || fail=1
done
exit $fail
