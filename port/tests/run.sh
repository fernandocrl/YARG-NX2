#!/bin/sh
# Host tests of the port's own code. Run in WSL.
set -eu
here="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
out="$(mktemp -d)"; trap 'rm -rf "$out"' EXIT
gcc -std=gnu99 -g -O1 -Wall -Wextra -Werror -fsanitize=address,undefined -o "$out/romap" "$here/test_romap.c"
"$out/romap"
[ $# -lt 1 ] || python3 "$here/check_commit.py" "$1"
