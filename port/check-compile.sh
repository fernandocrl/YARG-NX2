#!/bin/bash
# Compiles, without linking, the parts of the runtime that the port changes and
# that need only the Switch 2 devkit. Run in WSL: check-compile.sh <autorun checkout>
set -u
root="$(cd "$1" && pwd)"
D=/opt/devkitpro
out="$(mktemp -d)"; trap 'rm -rf "$out"' EXIT
CC="$D/devkitA64/bin/aarch64-none-elf-gcc"
flags=(-mcpu=cortex-a78c+crypto -mtp=soft -ftls-model=local-exec -fPIE -ffixed-x18 -O2
  -ffunction-sections -fdata-sections -std=gnu11 -Wall -Werror=implicit-function-declaration
  -D__SWITCH__ -D__SWITCH2__ -DYARG_NX2 -DSWITCH=1 -DNX -D_GNU_SOURCE
  -isystem "$D/libounce/include" -isystem "$D/portlibs/switch2/include" -isystem "$D/portlibs/switch/include")
wine=(-D__WINESRC__ -DWINE_UNIX_LIB -D_WIN64 -D_NTSYSTEM_ -D_ACRTIMP= -DWINBASEAPI= -DWINE_NO_TRACE_MSGS -DWINE_NO_DEBUG_MSGS
  -DWINE_NX_AMD64 -DWINE_NX_FEX -DWINE_NX_MESA_SWITCH -DWINE_NX_BOX64_INTERPRETER
  -I"$root/horizon-wine/syntax" -I"$root/include" -I"$root/dlls/ntdll" -I"$root/dlls/ntdll/unix")
pids=(); names=()
build() { # name, then arguments
  local name="$1"; shift
  ( "$CC" "${flags[@]}" "$@" -c -o "$out/$name.o" > "$out/$name.log" 2>&1 ) & pids+=($!); names+=("$name")
}
u="$root/dlls/ntdll/unix"
for f in horizon virtual signal_arm64 server sync thread; do build "$f" "${wine[@]}" "$u/$f.c"; done
build fex_jit "$root/horizon-wine/source/fex_jit.c"
build fex_unix "${wine[@]}" "$root/horizon-wine/source/fex_unix.c"
build winnx_vulkan "${wine[@]}" -I"$root/horizon-wine/switch-shims" -I"$root/dlls/win32u" "$root/dlls/win32u/winnx_vulkan.c"
bad=0
for i in "${!pids[@]}"; do
  if wait "${pids[$i]}"; then echo "ok    ${names[$i]}  ($(grep -c 'warning:' "$out/${names[$i]}.log") warnings)"
  else echo "FAIL  ${names[$i]}"; grep -E 'error' "$out/${names[$i]}.log" | head -12; bad=1; fi
done
# A system call outside the host game's rights ends the process without a word.
if [ -f "$out/horizon.o" ]; then
  echo "refused system calls still referenced:"
  for f in "$out"/*.o; do "$D/devkitA64/bin/aarch64-none-elf-nm" -A -u "$f"; done |
    grep -E 'svc(Un)?MapProcess|svcSetProcessMemoryPermission|svc(Create|Control)CodeMemory' | sed "s#$out/##" || echo "  none"
fi
exit $bad
