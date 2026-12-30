#!/bin/bash
# Applies the port again to a clean Autorun and builds.   rebuild.sh <work folder>
# Only the files that apply.py changes are reset.
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; work="$(cd "$1" && pwd)"; tree="$work/autorun"; log="$work/build.log"
keep="$(mktemp -d)"; trap 'rm -rf "$keep"' EXIT
files="$( (git -C "$tree" diff --name-only; python3 -I "$here/apply.py" --files) | sort -u)"
git -C "$tree" worktree prune
git -C "$tree" archive HEAD $files | tar -x -C "$keep" || exit 1
mkdir -p "$keep/dlls/ntdll/unix" "$keep/horizon-wine/source"
python3 -I "$here/apply.py" "$keep" || exit 1
# Unchanged files keep their time, so ninja builds only what changed.
(cd "$keep" && find . -type f) | while read -r f; do cmp -s "$keep/$f" "$tree/$f" || cp "$keep/$f" "$tree/$f"; done
JOBS="${JOBS:-6}" bash "$here/build.sh" "$work" > "$log" 2>&1; code=$?
grep -E ' error[: ]|FAILED:|CMake Error|undefined reference|multiple definition|cannot find|refused|system call|read in' "$log" | cut -c1-240 | sort | uniq -c | sort -rn | head -60
echo "build exit $code"; exit $code
