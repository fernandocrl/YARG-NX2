#!/bin/bash
# Builds FEX's ARM64EC module.   build-fex.sh <work folder> <source folder> <build folder>
set -euo pipefail
work="$(cd "$1" && pwd)"; src="$(cd "$2" && pwd)"; out="$3"
export PATH="$work/llvm-mingw-20260505-ucrt-ubuntu-22.04-x86_64/bin:$PATH"
[ -f "$out/build.ninja" ] || cmake -S "$src" -B "$out" -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE="$src/Data/CMake/toolchain_mingw.cmake" -DMINGW_TRIPLE=arm64ec-w64-mingw32 \
  -DCMAKE_BUILD_TYPE=Release -DOVERRIDE_VERSION=FEX-2612.1 -DOVERRIDE_HASH=89de358992ff7d14a789010f320d067866d9697d \
  -DENABLE_LTO=OFF -DBUILD_TESTING=OFF -DBUILD_FEXCONFIG=OFF -DENABLE_JEMALLOC_GLIBC_ALLOC=OFF \
  -DENABLE_OFFLINE_TELEMETRY=OFF -DTUNE_CPU=none -DFEX_HORIZON=ON -DFEX_HORIZON_ABI_DIR="$work/autorun/horizon-wine/fex"
cmake --build "$out" --target arm64ecfex -j "${JOBS:-7}"
