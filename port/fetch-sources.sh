#!/bin/bash
# Gets the projects that the port is made of, at the revisions it is made for.   fetch-sources.sh <work folder>
# Nothing here is changed by this script except FEX, which gets Autorun's own horizon.patch.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; mkdir -p "$1"; work="$(cd "$1" && pwd)"
get() { # folder, address, revision
  local d="$work/$1"
  mkdir -p "$d"; [ -d "$d/.git" ] || { git -C "$d" init -q; git -C "$d" remote add origin "$2"; }
  [ "$(git -C "$d" rev-parse -q --verify HEAD || true)" = "$3" ] && return
  git -C "$d" fetch -q --depth=1 origin "$3"; git -C "$d" checkout -q --detach "$3"
}
get autorun https://github.com/autorunhq/autorun.git 19945cb65bf28a13173b7db3564eafbe00f47c9d & a=$!
get dlls https://github.com/autorunhq/autorun-horizon-dlls.git 67e2303dee9191b7ce4e2d1ccb47957d15c8a98b & b=$!
get kaihen https://github.com/ouncebrew/kaihen.git 94ad64a5ee27e68bcd3e2f5610e97c1947a8873f & c=$!
wait $a; wait $b; wait $c
if [ ! -d "$work/fex-nx2" ]; then
  bash "$here/fetch-fex.sh" "$work"
  git -C "$work/fex" apply "$work/autorun/horizon-wine/fex/horizon.patch"
  cp -a "$work/fex" "$work/fex-nx2"
fi
echo "sources ready in $work"
