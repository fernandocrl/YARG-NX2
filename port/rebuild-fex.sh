#!/bin/bash
# Applies the FEX changes to clean source and builds.   rebuild-fex.sh <work folder>
# After rebuild.sh, which has the interface that both sides share.
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; work="$(cd "$1" && pwd)"; log="$work/fex-nx2.log"
keep="$(mktemp -d)"; trap 'rm -rf "$keep"' EXIT
files="$(grep -oE '^ *edit\("[^"]+"' "$here/fex/apply.py" | cut -d'"' -f2 | sort -u)"
tar -C "$work/fex" -c $files | tar -x -C "$keep" || exit 1
python3 -I "$here/fex/apply.py" "$keep" || exit 1
# Unchanged files keep their time, so ninja builds only what changed.
for f in $files; do cmp -s "$keep/$f" "$work/fex-nx2/$f" || cat "$keep/$f" > "$work/fex-nx2/$f"; done
bash "$here/build-fex.sh" "$work" "$work/fex-nx2" "$work/build-fex-nx2" > "$log" 2>&1; code=$?
grep -E 'error:|FAILED:|undefined symbol' "$log" | cut -c1-240 | head -30
echo "FEX build exit $code"; exit $code
