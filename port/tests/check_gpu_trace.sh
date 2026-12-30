#!/bin/bash
# The driver's service calls go through gpu_trace.c, and the text console is
# closed before OpenGL starts.   check_gpu_trace.sh <objdump> <elf> <gpu_trace.c>
set -u
want=$(grep -c '^TRACE' "$3")
"$1" -d "$2" --no-show-raw-insn | awk -v want="$want" '
  /^[0-9a-f]+ <.*>:/ { fn = $2 }
  /\tbl\t/ {
    if (fn ~ /^<__wrap_(gsv|nv|vi2)/ && $NF ~ /^<(begin|end)[.>]|wine_nx_runtime_trace/) traced[fn] = 1
    if (fn == "<nvkmd_nvgpu_native_runtime_open>:") { if ($NF ~ /__wrap_gsvOpenGpu/) gpu = 1; if ($NF == "<gsvOpenGpu>") bad = 1 }
    if (fn == "<display_funcs_init>:" && $NF ~ /yarg_nx2_gpu_prepare/ && !egl) first = 1
    if (fn == "<display_funcs_init>:" && $NF ~ /egl_init/) egl = 1
    if ($NF ~ /yarg_nx2_gpu_prepare/) print "prepared in", fn
  }
  /<yarg_nx2_gpu_prepare>:/ { p = 1 }
  END { for (f in traced) n++
        print n + 0, "of", want, "calls traced; driver uses them:", gpu + 0, "; console closed before OpenGL:", first + 0
        exit !(n == want && gpu && !bad && first && p) }'
