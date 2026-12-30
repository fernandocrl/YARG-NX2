#!/bin/bash
# Compiler and FEX source for the modified CPU module.   fetch-fex.sh <work folder>
# FEX-2612.1, which Autorun's horizon.patch is for.
set -euo pipefail
work="$(cd "$1" && pwd)"; rev=89de358992ff7d14a789010f320d067866d9697d
name=llvm-mingw-20260505-ucrt-ubuntu-22.04-x86_64
compiler() {
  [ -x "$work/$name/bin/arm64ec-w64-mingw32-clang" ] && return
  curl -fsSL -o "$work/$name.tar.xz" "https://github.com/mstorsjo/llvm-mingw/releases/download/20260505/$name.tar.xz"
  tar -xJf "$work/$name.tar.xz" -C "$work"
}
fex() {
  mkdir -p "$work/fex"; cd "$work/fex"
  [ -d .git ] || { git init -q; git remote add origin https://github.com/FEX-Emu/FEX.git; }
  git fetch -q --depth=1 origin "$rev"; git checkout -q --detach "$rev"
  git submodule update -q --init --depth=1 --jobs 6 External/fmt External/xxhash External/range-v3 \
    External/unordered_dense External/rpmalloc Source/Common/cpp-optparse
}
compiler & c=$!; fex & f=$!; wait $c; wait $f
sha256sum "$work/$name.tar.xz"; git -C "$work/fex" rev-parse HEAD; git -C "$work/fex" submodule status | grep -v '^-'
du -sh "$work/fex" "$work/$name"
