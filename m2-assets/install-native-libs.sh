#!/usr/bin/env bash
# Reconstruct the gmsh runtime native-lib closure from the pinned debs in m2-assets/debs.
# Fully offline (no network): every deb is hash-pinned in SHA256SUMS.
#
# Usage:  bash m2-assets/install-native-libs.sh [TARGET_DIR]
#         TARGET_DIR defaults to <repo>/.venv/native  (Debian layout: <TARGET>/usr/lib/x86_64-linux-gnu)
#
# Then run gmsh with:
#   export LD_LIBRARY_PATH="$TARGET_DIR/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
set -euo pipefail
ASSETS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$ASSETS/.." && pwd)"
TARGET="${1:-$REPO/.venv/native}"

# Verify pin integrity first (fail closed on any mismatch).
( cd "$ASSETS" && sha256sum -c SHA256SUMS --status ) || {
  echo "ERROR: SHA256SUMS verification failed; refusing to install." >&2
  exit 1
}

mkdir -p "$TARGET"
n=0
for d in "$ASSETS"/debs/*.deb; do
  dpkg-deb -x "$d" "$TARGET"
  n=$((n+1))
done
echo "installed $n debs into $TARGET"
echo "native libs: $(find "$TARGET" -name '*.so*' | wc -l)"