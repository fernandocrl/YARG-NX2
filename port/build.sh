#!/bin/bash
# Builds yarg.nro. Run after fetch-deps.sh and apply.py.   build.sh <work folder>
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; work="$(cd "$1" && pwd)"
export DEVKITPRO="$work/devkitpro" PATH="$work/host/usr/bin:$PATH"
export BISON_PKGDATADIR="$work/host/usr/share/bison" M4="$work/host/usr/bin/m4"
export LD_LIBRARY_PATH="$work/host/usr/lib/x86_64-linux-gnu"
jobs="${JOBS:-$(( ($(nproc) + 1) / 2 ))}"; export WINE_NX_JOBS="$jobs"
bin="$DEVKITPRO/devkitA64/bin/aarch64-none-elf"
headers="$work/build-headers"; build="$work/build-switch2"
# Wine's own tools write the COM headers. No Windows code is built here, so no
# Windows compiler is needed.
if [ ! -f "$headers/.done" ]; then
  mkdir -p "$headers"; cd "$headers"
  "$work/autorun/configure" --enable-win64 --without-mingw --disable-tests --without-x --without-freetype \
    --without-alsa --without-pulse --without-dbus --without-fontconfig --without-udev --without-usb \
    --without-gstreamer --without-vulkan --without-opengl > configure.log 2>&1 || { tail -20 configure.log; exit 1; }
  make -j"$jobs" include/all > make.log 2>&1 || { tail -30 make.log; exit 1; }
  touch .done
fi
mkdir -p "$build"
python3 -I "$here/src/svc_guard.py" "$bin-objdump" "$DEVKITPRO/libounce/lib/libounce_core.a" "$build"
cmake -S "$work/autorun/horizon-wine" -B "$build" -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_TOOLCHAIN_FILE="$here/cmake/switch2.cmake" -DYARG_NX2=ON -DWINE_NX_PE_BUILD_DIR="$headers" \
  -DWINE_NX_AMD64=ON -DWINE_NX_FEX=ON -DWINE_NX_BOX64_INTERPRETER=ON -DWINE_NX_BOX64_DYNAREC=OFF \
  -DWINE_NX_MESA_SWITCH_DIR="$DEVKITPRO/portlibs/switch2/lib" -DWINE_NX_LSFG=OFF -DWINE_NX_USB_STORAGE=OFF \
  -DWINE_NX_SHADER_ALLOC_CACHE=OFF
cmake --build "$build" --target wine-nx-runtime-nro -j "$jobs" -- -k 0
python3 -I "$here/tests/check_elf.py" "$bin-objdump" "$build/wine-nx-runtime.elf"
