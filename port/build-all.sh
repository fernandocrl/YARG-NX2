#!/bin/bash
# From nothing to the two release files.   build-all.sh <work folder> <output folder>
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; mkdir -p "$1" "$2"; work="$(cd "$1" && pwd)"; out="$(cd "$2" && pwd)"
bash "$here/fetch-sources.sh" "$work"
[ -d "$work/devkitpro" ] || bash "$here/fetch-deps.sh" "$work"
bash "$here/rebuild.sh" "$work"       # the program; needs the interface in autorun/horizon-wine/fex first
bash "$here/rebuild-fex.sh" "$work"   # the CPU translator
python3 -I "$here/package.py" "$work" "$out"
