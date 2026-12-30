#!/bin/bash
# Builds the tool that reads the console's crash reports.   build-crash-reader.sh <work folder> <output.nro>
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; work="$(cd "$1" && pwd)"; out="$2"
export DEVKITPRO="$work/devkitpro"; nx="$DEVKITPRO/libounce"; bin="$DEVKITPRO/devkitA64/bin/aarch64-none-elf"
t="$(mktemp -d)"; trap 'rm -rf "$t"' EXIT
"$bin-gcc" -O2 -Wall -mcpu=cortex-a78c+crypto -mtp=soft -ftls-model=local-exec -fPIE -D__SWITCH__ -D__SWITCH2__ -D_GNU_SOURCE \
  -I"$nx/include" "$here/crash-reader/main.c" -specs="$nx/switch.specs" -L"$nx/lib" -Wl,--gc-sections -lnx -lm -o "$t/r.elf"
"$DEVKITPRO/tools/bin/nacptool" --create "YARG crash reader" "YARG for Switch 2" 1.0 "$t/r.nacp"
"$DEVKITPRO/tools/bin/elf2nro" "$t/r.elf" "$out" --nacp="$t/r.nacp" --icon="$nx/default_icon.jpg"
"$bin-objdump" -d "$t/r.elf" | grep -oE 'svc\s+#0x[0-9a-f]+' | sort -u | tr '\n' ' '; echo; ls -l "$out" | cut -c20-
