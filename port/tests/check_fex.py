#!/usr/bin/env python3
"""Checks the modified FEX module.   check_fex.py <new dll> <original dll> <ntdll.dll on the card> <llvm bin folder>"""
import re, subprocess, sys
new, old, ntdll, llvm = sys.argv[1:]
def tool(*a): return subprocess.run([f"{llvm}/{a[0]}", *a[1:]], capture_output=True, text=True, check=True).stdout
def table(dll):
    text = tool("llvm-readobj", "--coff-exports", "--coff-imports", dll)
    exports = set(re.findall(r"Export \{[^}]*?Name: (\S+)", text)); imports = set()
    for block in re.findall(r"Import \{(.*?)\n\}", text, re.S):
        name = re.search(r"Name: (\S+)", block)[1].lower()
        imports |= {(name, s) for s in re.findall(r"Symbol: (\S*)", block)}
    return exports, imports
(e1, i1), (e0, i0) = table(new), table(old)
print("exports", len(e1), "missing", sorted(e0 - e1), "extra", sorted(e1 - e0))
print("imports", len(i1), "new", sorted(i1 - i0), "gone", sorted(i0 - i1))
missing = sorted(s for dll, s in i1 - i0 if dll != "ntdll.dll" or s not in table(ntdll)[0])
print("new imports the card lacks", missing)
bad = bool(e0 - e1 or missing)

# System registers: Horizon refuses all but these, and nothing can answer for a refused one.
# The CPU's ID registers are only read by code for other systems, which nothing may call.
funcs, reads, calls, at = [], [], set(), None
for l in tool("llvm-objdump", "-d", new).splitlines():
    if m := re.match(r"([0-9a-f]{16}) <(.*)>:", l): at = m[2]; funcs.append((int(m[1], 16), at)); continue
    if m := re.search(r"\tmrs\tx\d+, (\w+)", l): reads.append((at, m[1]))
    if m := re.search(r"\tbl?\t0x([0-9a-f]+)", l): calls.add((at, int(m[1], 16)))
start = {n: a for a, n in funcs}
def called(f, seen=()): return [c for c, a in calls if a == start[f] and c != f and c not in seen and (c not in idle or called(c, (*seen, f)))]
idle = {f for f, r in reads if r.endswith("_EL1")}
allowed = {"CNTPCT_EL0", "CNTFRQ_EL0", "TPIDRRO_EL0", "CTR_EL0", "FPCR", "FPSR", "NZCV"}
refused = sorted({(f, r) for f, r in reads if r not in allowed and (f not in idle or called(f))})
print("system registers", sorted({r for _, r in reads if r in allowed}), "| refused:", refused, "| only in unused code:", sorted(idle))
bad |= bool(refused)

# The register save: every register must land in its own ARM64_NT_CONTEXT field.
code = [l.split("\t", 1)[1].replace("\t", " ").strip() for l in tool("llvm-objdump", "-d", "--no-show-raw-insn", new).splitlines()
        if re.match(r"\s*[0-9a-f]+:?\s*\t", l)]
starts = [i for i, l in enumerate(code) if re.match(r"sub sp, sp, #0x390", l) and code[i + 1].startswith("stp x0, x1, [sp, #0x8]")]
if len(starts) != 1: sys.exit(f"SuspendPointHandler found {len(starts)} times")
body = code[starts[0]:]; body = body[:next(i for i, l in enumerate(body) if l.startswith("bl "))]
print("\n".join(body))
val, mem = {r: r for r in [f"x{i}" for i in range(31)] + [f"q{i}" for i in range(32)]}, {}
regs = lambda r: r if r[0] in "xq" else "x" + r[1:]
for l in body[1:]:
    op, a = l.split(" ", 1); a = a.split("//")[0].strip()
    if m := re.match(r"(\w+)(?:, (\w+))?, \[sp(?:, #(0x[0-9a-f]+|\d+))?\]$", a):
        size, at = {"x": 8, "q": 16, "w": 4}[a[0]], int(m[3] or "0", 0)
        for k, r in enumerate(x for x in m.groups()[:2] if x):
            assert not set(range(at + k * size, at + (k + 1) * size)) & {b for o, (_, s) in mem.items() for b in range(o, o + s)}, l
            mem[at + k * size] = (val[regs(r)], size)
    else:
        d = regs(a.split(",")[0])
        if op == "mrs": val[d] = a.split(", ")[1].lower()
        elif op == "msr": pass
        elif op == "movk": val[d] += "|" + a.split(", ", 1)[1]
        else: val[d] = a.split(", ", 1)[1]
want = {0x8 + 8 * i: (f"x{i}", 8) for i in range(31)} | {0x110 + 16 * i: (f"q{i}", 16) for i in range(32)}
want |= {4: ("nzcv", 4), 0x100: ("sp, #0x390", 8), 0x108: ("x10", 8), 0x310: ("fpcr", 4), 0x314: ("fpsr", 4)}
for at, w in want.items():
    if mem.get(at) != w: print(f"WRONG at {at:#x}: {mem.get(at)} should be {w}"); bad = True
print("flags word:", mem.get(0), "| extra fields:", sorted(set(mem) - set(want) - {0}))
print("FAILED" if bad else "ok"); sys.exit(bad)
