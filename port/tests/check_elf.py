#!/usr/bin/env python3
"""Refuses an ELF holding an instruction that ends a Switch 2 game process: a
system call outside its rights, or a read of CNTVCT_EL0 or an ID register.

    check_elf.py <objdump> <elf>"""
import re, subprocess, sys

ALLOWED = {*range(0x01, 0x2A), 0x2C, 0x2D, *range(0x32, 0x37), 0x80}
function, bad, calls = None, [], 0
with subprocess.Popen([sys.argv[1], "-d", sys.argv[2]], stdout=subprocess.PIPE, text=True) as dump:
    for line in dump.stdout:
        if m := re.match(r"[0-9a-f]+ <(.+)>:", line): function = m[1]
        elif m := re.search(r"\tsvc\t#0x([0-9a-f]+)", line):
            calls += 1
            if int(m[1], 16) not in ALLOWED: bad.append(f"system call 0x{m[1]} in {function}")
        elif m := re.search(r"\tmrs\tx\d+, (cntvct_el0|id_\w+|midr_el1|mpidr_el1|revidr_el1)", line):
            bad.append(f"{m[1]} read in {function}")
assert dump.returncode == 0 and calls, "objdump failed or found no system call"
print(*sorted(set(bad)), sep="\n")
print(f"{calls} system calls, {len(bad)} instructions refused")
sys.exit(bool(bad))
