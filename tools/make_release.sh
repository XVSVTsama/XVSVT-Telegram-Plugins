#!/usr/bin/env bash
# Maintainer only. Prepare a signed release locally; pushing is a separate, manual step.
# Usage: bash tools/make_release.sh vYYYY.MM.DD      (same day again: vYYYY.MM.DD.2, .3, ...)
# Needs commit/tag signing configured (git config gpg.format ssh, user.signingkey, tag.gpgsign).
set -euo pipefail
TAG="${1:?usage: make_release.sh vYYYY.MM.DD[.N]}"
[[ "$TAG" =~ ^v[0-9]{4}\.[0-9]{2}\.[0-9]{2}(\.[0-9]+)?$ ]] || { echo "tag must look like v2026.12.10 or v2026.12.10.2"; exit 1; }
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
[ -z "$(git status --porcelain)" ] || { echo "working tree not clean"; exit 1; }
[ "$(git branch --show-current)" = "main" ] || { echo "release from main"; exit 1; }
git rev-parse -q --verify "refs/tags/$TAG" >/dev/null && { echo "tag $TAG exists"; exit 1; }
KEY="$(git config user.signingkey)"
python3 tools/build_all.py
bash tools/test_all.sh
cp dist/SHA256SUMS release/SHA256SUMS
rm -f release/SHA256SUMS.sig
ssh-keygen -Y sign -f "$KEY" -n file release/SHA256SUMS
ssh-keygen -Y verify -f keys/allowed_signers -I "$(git config user.email)" -n file -s release/SHA256SUMS.sig < release/SHA256SUMS
python3 tools/build_all.py --check
git add release/SHA256SUMS release/SHA256SUMS.sig
git commit -S -m "Release $TAG"
git tag -s "$TAG" -m "Release $TAG"
bash tools/verify.sh "$TAG"
echo
echo "Ready. Publish with:  git push origin main \"$TAG\""
