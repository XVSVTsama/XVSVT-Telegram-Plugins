#!/usr/bin/env bash
# Usage: bash tests/run_all.sh [PLUGIN_FILE] [EXTERALESS_PY_SDK_DIR] [NAGRAMXF_SDK_DIR]
# PLUGIN_FILE defaults to src/video_max_quality.py.
# EXTERALESS_PY_SDK_DIR: exteraless TMessagesProj/src/main/python (or the client repo root).
#   Enables mock_vmq_test (needs this SDK) and the exteraless compat test.
# NAGRAMXF_SDK_DIR: unpacked plugins_pysdk SDK, the sdk-arm64-v8a.zip itself, or the NagramXF repo root.
#   compat_vmq_test.py also reads the client Java source (found by walking up from the SDK path,
#   or set VMQ_JAVA_SRC=<client>/TMessagesProj/src/main/java when the SDK was unpacked elsewhere).
# Compat tests run only when SDK dirs are given.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
PLUG="$(realpath "${1:-$HERE/../src/video_max_quality.py}")"
cd "$HERE"
fail=0
python3 -c "import sys; compile(open(sys.argv[1],encoding='utf-8').read(), sys.argv[1], 'exec')" "$PLUG" && echo "PASS compile" || { echo "FAIL compile"; fail=1; }
python3 -c "import ast,sys; t=ast.parse(open(sys.argv[1],encoding='utf-8').read()); v={n.targets[0].id:ast.literal_eval(n.value) for n in t.body if isinstance(n,ast.Assign) and len(n.targets)==1 and getattr(n.targets[0],'id','').startswith('__')}; sys.exit(0 if v.get('__id__')=='video_max_quality' and v.get('__permissions__')==['hooks','messages.send'] else 1)" "$PLUG" && echo "PASS metadata" || { echo "FAIL metadata"; fail=1; }
EXT="${2:-}"
if [ -n "$EXT" ] && [ -d "$EXT/TMessagesProj/src/main/python" ]; then EXT="$EXT/TMessagesProj/src/main/python"; fi
if [ -n "$EXT" ]; then
  out=$(cd "$EXT" && python3 "$HERE/mock_vmq_test.py" "$PLUG" 2>&1)
  if echo "$out" | grep -qE "FAIL|Traceback"; then echo "$out"; echo "FAIL mock_vmq_test"; fail=1; else echo "PASS mock_vmq_test ($(echo "$out" | grep -c '^PASS') checks)"; fi
else
  echo "SKIP mock_vmq_test (needs exteraless SDK dir as 2nd argument)"
fi
out=$(python3 mock_vmq_export_import_test.py "$PLUG" 2>&1); echo "$out" | tail -1
echo "$out" | grep -q "ALL PASS" || fail=1
for pair in "$EXT exteraless" "${3:-} NagramXF"; do
  set -- $pair; [ $# -eq 2 ] || { echo "SKIP compat ${pair# }"; continue; }
  r=$(python3 compat_vmq_test.py "$1" "$2" "$PLUG" 2>/dev/null | grep "FAIL\|RESULT"); echo "${r:-FAIL compat $2 (no output)}"
  echo "$r" | grep -q "RESULT $2 PASS" || fail=1
done
exit $fail
