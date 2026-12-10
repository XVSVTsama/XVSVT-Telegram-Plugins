#!/usr/bin/env bash
# Run every plugin's offline mock tests against the built files in dist/.
# Usage: bash tools/test_all.sh            (run python3 tools/build_all.py first)
# Client-SDK compat tests are optional; see each plugins/<id>/tests/run_all.sh.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
fail=0
for id in auto_chat_translate jump_to_latest visual_privacy storage_tuner video_max_quality; do
  echo "=== $id"
  f="$ROOT/dist/$id.plugin"; [ -f "$f" ] || f="$ROOT/dist/held/$id.plugin"
  bash "$ROOT/plugins/$id/tests/run_all.sh" "$f" || fail=1
done
[ $fail -eq 0 ] && echo "ALL TESTS PASSED" || echo "SOME TESTS FAILED"
exit $fail
