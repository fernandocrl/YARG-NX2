#!/bin/bash
# Builds the kaiHEN plugin that saves the last trace.   build-trace-helper.sh <work folder> <output.nso>
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; work="$(cd "$1" && pwd)"; out="$2"
export DEVKITPRO="$work/devkitpro"; nx="$DEVKITPRO/libounce"; bin="$DEVKITPRO/devkitA64/bin/aarch64-none-elf"; kaihen="$work/kaihen/libkaihen"  # the devkit's copy is older
t="$(mktemp -d)"; trap 'rm -rf "$t"' EXIT
"$bin-gcc" -std=gnu11 -O2 -Wall -Wextra -Werror -mcpu=cortex-a78c+crypto -mtp=soft -fPIE -ffunction-sections -fdata-sections \
  -D__SWITCH__ -D__SWITCH2__ -I"$kaihen/include" -I"$nx/include" -c "$here/trace-helper/main.c" -o "$t/m.o"
for f in runtime server; do
  "$bin-g++" -std=gnu++20 -O2 -Wall -Wextra -Wno-missing-field-initializers -fno-exceptions -fno-rtti -mcpu=cortex-a78c+crypto -mtp=soft -fPIE \
    -ffunction-sections -fdata-sections -D__SWITCH__ -D__SWITCH2__ -I"$kaihen/include" -I"$nx/include" -c "$kaihen/source/plugin_$f.cpp" -o "$t/$f.o"
done
"$bin-g++" -mcpu=cortex-a78c+crypto -mtp=soft -fPIE -specs="$nx/switch.specs" -Wl,--gc-sections "$t/m.o" "$t/runtime.o" "$t/server.o" \
  -L"$nx/lib" -lounce_core -o "$t/m.elf"
"$DEVKITPRO/tools/bin/elf2nso" "$t/m.elf" "$out"
"$bin-objdump" -d "$t/m.elf" | grep -oE 'svc\s+#0x[0-9a-f]+' | sort -u | tr '\n' ' '; echo
"$bin-size" "$t/m.elf"; ls -l "$out" | cut -c20-
