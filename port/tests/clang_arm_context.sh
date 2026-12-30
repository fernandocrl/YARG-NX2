#!/bin/bash
# WINE_NX_HOST_CC for check_horizon_suspend.py on an x86 PC: the test names ARM registers.
for a in "$@"; do case "$a" in */wine-nx-suspend-*.c) n=$(grep -n '^#include' "$a" | tail -1 | cut -d: -f1)
  sed -i "${n}a #define CONTEXT ARM64_NT_CONTEXT" "$a";; esac; done
exec /usr/bin/clang "$@"
