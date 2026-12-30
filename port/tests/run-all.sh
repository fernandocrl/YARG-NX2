#!/bin/bash
# Every check of the port that runs on the PC, several at a time.
#   run-all.sh <work folder> [<unpacked official YARG folder>]     after rebuild.sh and rebuild-fex.sh
# With YARG's folder also the checks that read its files; nothing in it is changed.
here="$(cd "$(dirname "$0")" && pwd)"; port="$(dirname "$here")"; work="$(cd "$1" && pwd)"; yarg="${2:-}"
A="$work/autorun"; T="$work/checks"; rm -rf "$T"; mkdir -p "$T"; cd "$A" || exit 1
B="$work/devkitpro/devkitA64/bin/aarch64-none-elf-"; ELF="$work/build-switch2/wine-nx-runtime.elf"
L="$work/llvm-mingw-20260505-ucrt-ubuntu-22.04-x86_64/bin"; FEX="$work/fex-nx2"; DLL="$work/build-fex-nx2/Bin/libarm64ecfex.dll"
S="$work/dlls/switch/wine"; H="$port/src"; HW="$A/horizon-wine"
go() { # name, command
  local n="$1"; shift
  ( timeout 280 "$@" > "$T/$n.log" 2>&1; c=$?; echo "$c" > "$T/$n.exit"
    [ $c = 0 ] && echo "ok    $n: $(tail -1 "$T/$n.log" | cut -c1-120)" || { echo "FAIL  $n ($c)"; tail -5 "$T/$n.log" | cut -c1-200; } ) &
  while [ "$(jobs -rp | wc -l)" -ge "${JOBS:-6}" ]; do sleep 0.1; done
}
c() { # name, sanitizer or -, compiler arguments ... -- program arguments
  local n="$1" s="$2" args=() run=(); shift 2
  while [ $# -gt 0 ] && [ "$1" != -- ]; do args+=("$1"); shift; done; shift
  [ "$s" = - ] || args+=("-fsanitize=$s"); [ "$s" = thread ] && run=(setarch -R)
  go "$n" bash -c 'out="$1"; cd "$2" || exit; shift 2; a=(); while [ "$1" != -- ]; do a+=("$1"); shift; done; shift
    gcc -g -O1 -w "${a[@]}" -o "$out" -lpthread -lm || exit; mkdir -p "$out.d"; cd "$out.d" && "$@"' _ "$T/$n" "$here" "${args[@]}" -- "${run[@]}" "$T/$n" "$@"
}
AU=address,undefined
# The slow ones first.
for n in commit_chunks horizon_suspend server_pool open_file_copy core_affinity shader_affinity directory_names file_identity xinput_keystrokes; do
  if [ $n = horizon_suspend ]; then go wine_$n env WINE_NX_HOST_CC="$here/clang_arm_context.sh" python3 "$HW/tests/check_$n.py"
  else go wine_$n python3 "$HW/tests/check_$n.py"; fi
done
go commit sh "$here/run.sh" "$A"
c mic $AU test_mic.c --
c mic_threads thread test_mic.c --
# The PC has another instruction to read the time.
mkdir -p "$T/pc"; cp -r "$H" "$here" "$T/pc/"; sed -i 's/__asm__ volatile( "mrs %0, cntpct_el0" : "=r"(value) );/value = __builtin_ia32_rdtsc();/' "$T/pc/src/last_trace.c"
c vk_keep $AU "$T/pc/tests/test_vk_keep.c" --
c vk_keep_threads thread "$T/pc/tests/test_vk_keep.c" --
go elf python3 "$here/check_elf.py" "${B}objdump" "$ELF"
go gpu_trace bash "$here/check_gpu_trace.sh" "${B}objdump" "$ELF" "$H/gpu_trace.c"
go fd_cache bash "$here/check_file_fd_cache.sh" "$A"
go thread_table python3 "$here/check_thread_table.py" "$A"
c open_files - -Iopen_files open_files/test.c --
c free_range - -I"$A/dlls/ntdll/unix" test_free_range.c --
c buttons - -DYARG_NX2 -I"$HW/source" test_buttons.c "$HW/source/input_profile.c" -- "$port/card/YARG/YARG.wine-nx.txt"
c fex_heap - test_fex_heap.c --
c code_map - test_code_map.c --
c crash_report - test_crash_report.c --
c last_steps - test_last_steps.c -- x.steps
c last_trace - "$T/pc/tests/test_last_trace.c" "$T/pc/src/last_trace.c" -- x.last
c fex_jit - -I"$HW/source" "$HW/source/fex_jit.c" "$HW/tests/fex_jit.c" fex_jit_stub.c --
c nx_keyboard $AU -Ifake_switch test_nx_keyboard.c --
c nx_keyboard_threads thread -Ifake_switch test_nx_keyboard.c --
c yarg_settings $AU test_yarg_settings.c --
c cpu_boost $AU test_cpu_boost.c --
c frame_times $AU test_frame_times.c --
go features python3 "$here/check_features.py" "$work/build-switch2/horizon_dll_features.h" "$S/horizon-dlls/manifest.json"
go dlls python3 "$here/check_dlls.py" "$S/drive_c/windows/system32"
go fex python3 "$here/check_fex.py" "$DLL" "$S/drive_c/windows/system32/libarm64ecfex.dll" "$S/drive_c/windows/system32/ntdll.dll" "$L"
go emitter sh -c "clang++ -std=c++20 -O1 -w -DFEX_HORIZON -DFMT_HEADER_ONLY -I'$FEX/CodeEmitter' -I'$FEX/FEXCore/include' -I'$FEX/FEXHeaderUtils' -I'$FEX/External/fmt/include' -I'$HW/fex' '$here/test_emitter.cpp' -o '$T/emitter' && '$T/emitter'"
if [ -n "$yarg" ]; then
  go look_for_mono python3 "$here/test_look_for_mono.py" "$FEX" "$yarg/MonoBleedingEdge/EmbedRuntime/mono-2.0-bdwgc.dll" "$yarg/UnityPlayer.dll" "$yarg/YARG_Data/Plugins/x86_64/bass.dll"
  go imports python3 "$here/check_imports.py" "$yarg" "$S/drive_c/windows/system32"
  cp "$yarg/YARG_Data/boot.config" "$T/boot.copy" && chmod u+w "$T/boot.copy"
  c boot_config $AU test_boot_config.c -- tmp.config "$T/boot.copy"
fi
wait
failed=$(grep -Lx 0 "$T"/*.exit | wc -l); echo "$(ls "$T"/*.exit | wc -l) checks, $failed failed"; exit $((failed > 0))
