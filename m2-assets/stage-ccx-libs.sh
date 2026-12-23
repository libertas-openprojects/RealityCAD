#!/usr/bin/env bash
# Stage the ccx runtime closure into m2-assets/ccx/lib (self-contained, soname-named).
# Run inside a bookworm container with the build tree present and runtime libs installed:
#   apt-get update && apt-get install -y libopenblas0 libarpack2 libgfortran5 libgomp1
set -euo pipefail
ASSETS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN="$ASSETS/ccx/bin/CalculiX"
LIB="$ASSETS/ccx/lib"
# glibc-family libs stay on the system (ld.so coupling); everything else is staged.
# ERE (used with grep -qE, NOT a bash case glob): match glibc sonames + the dynamic loader.
SYS_RE='^lib(c|m|mvec|pthread|dl|rt|resolv|nsl|anl|util|crypt|nss|BrokenInput)\.so|^ld-linux'

rm -rf "$LIB" && mkdir -p "$LIB"

copy_closure() {  # $1 = elf path; copies non-system resolved deps into $LIB under requested sonames
  local elf="$1" line soname path real base
  while read -r line; do
    case "$line" in *"=> "*) ;; *) continue ;; esac
    soname="$(echo "$line" | awk '{print $1}')"
    path="$(echo "$line" | grep -o '/[^ ]*\.so[^ ]*' | head -1)"
    [ -z "$path" ] && continue
    base="$(basename "$soname")"
    if printf '%s\n' "$base" | grep -qE "$SYS_RE"; then continue; fi
    if [ ! -e "$LIB/$base" ]; then
      cp -L "$path" "$LIB/$base"
      echo "staged: $base <- $path"
      copy_closure "$LIB/$base"   # transitive
    fi
  done < <(ldd "$elf" 2>/dev/null)
}

copy_closure "$BIN"

echo "--- staged lib dir:"
ls -la "$LIB"
du -sh "$LIB"