#!/usr/bin/env bash
# Usage: bash tests/run_all.sh [PLUGIN_FILE] [EXTERALESS_PY_SDK_DIR]
# PLUGIN_FILE defaults to src/video_max_quality.py. The mock test needs the exteraless
# Python SDK (TMessagesProj/src/main/python) and runs only when that directory is given.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
PLUG="$(realpath "${1:-$HERE/../src/video_max_quality.py}")"
cd "$HERE"
fail=0
python3 -c "import sys; compile(open(sys.argv[1],encoding='utf-8').read(), sys.argv[1], 'exec')" "$PLUG" && echo "PASS compile" || { echo "FAIL compile"; fail=1; }
python3 -c "import ast,sys; t=ast.parse(open(sys.argv[1],encoding='utf-8').read()); v={n.targets[0].id:ast.literal_eval(n.value) for n in t.body if isinstance(n,ast.Assign) and len(n.targets)==1 and getattr(n.targets[0],'id','').startswith('__')}; sys.exit(0 if v.get('__id__')=='video_max_quality' and v.get('__permissions__')==['hooks','messages.send'] else 1)" "$PLUG" && echo "PASS metadata" || { echo "FAIL metadata"; fail=1; }
if [ -n "${2:-}" ]; then
  out=$(cd "$2" && python3 "$HERE/mock_test.py" "$PLUG" 2>&1)
  if echo "$out" | grep -qE "FAIL|Traceback"; then echo "$out"; echo "FAIL mock_test"; fail=1; else echo "PASS mock_test ($(echo "$out" | grep -c '^PASS') checks)"; fi
else
  echo "SKIP mock_test (needs exteraless SDK dir as 2nd argument)"
fi
exit $fail
