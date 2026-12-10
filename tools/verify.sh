#!/usr/bin/env bash
# Verify a release yourself. Needs git, python3 (3.12 pinned) and ssh-keygen (OpenSSH 8.2+).
#
#   bash tools/verify.sh vYYYY.MM.DD          in a clone: checks the tag signature, the signature on
#                                             release/SHA256SUMS, then rebuilds from source and
#                                             compares every plugin byte for byte
#   bash tools/verify.sh --files DIR          for downloaded release assets in DIR (the .plugin files,
#                                             SHA256SUMS and SHA256SUMS.sig): checks the signature
#                                             and the hashes
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SIGNERS="$ROOT/keys/allowed_signers"
IDENTITY="221306796+XVSVTsama@users.noreply.github.com"

verify_sums() {  # $1 = SHA256SUMS, $2 = SHA256SUMS.sig
  ssh-keygen -Y verify -f "$SIGNERS" -I "$IDENTITY" -n file -s "$2" < "$1"
}

if [ "${1:-}" = "--files" ]; then
  DIR="${2:?usage: verify.sh --files DIR}"
  verify_sums "$DIR/SHA256SUMS" "$DIR/SHA256SUMS.sig"
  (cd "$DIR" && sha256sum -c SHA256SUMS)
  echo "OK: SHA256SUMS signature valid and all files match"
  exit 0
fi

TAG="${1:?usage: verify.sh <tag> | --files DIR}"
cd "$ROOT"
git -c gpg.ssh.allowedSignersFile="$SIGNERS" tag -v "$TAG"
TREE="$(mktemp -d)"
trap 'rm -rf "$TREE"' EXIT
git archive "$TAG" | tar -x -C "$TREE"
verify_sums "$TREE/release/SHA256SUMS" "$TREE/release/SHA256SUMS.sig"
python3 "$TREE/tools/build_all.py" --check
echo "OK: $TAG is signed, SHA256SUMS is signed, and a fresh build matches it byte for byte"
