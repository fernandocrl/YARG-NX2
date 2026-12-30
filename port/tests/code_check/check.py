#!/usr/bin/env python3
"""Runs the start of each translated function, from the ARM code that CodeSizeValidation wrote.
check.py <code.bin> <guest.bin> <llvm bin folder>"""
import re, struct, subprocess, sys, binascii
raw, guest, llvm = open(sys.argv[1], "rb").read(), bytearray(open(sys.argv[2], "rb").read()), sys.argv[3]
M, funcs, o, count = (1 << 64) - 1, {}, 0, 0
while o < len(raw):
    rip, at, size, checks, entry = struct.unpack_from("<5Q", raw, o); o += 40
    funcs[rip] = (0, raw[o:o + size], entry - at); o += size; count = checks or count
def listing(at, code):
    open("f.bin", "wb").write(code)
    subprocess.run([f"{llvm}/llvm-objcopy", "-I", "binary", "-O", "elf64-littleaarch64", "--rename-section=.data=.text,code", "f.bin", "f.o"], check=True)
    out = subprocess.run([f"{llvm}/llvm-objdump", "-d", "--no-show-raw-insn", "--mattr=+all", "-z", "f.o"], capture_output=True, text=True, check=True).stdout
    return {int(m[1], 16): m[2].split("//")[0].split("<")[0].strip().replace("\t", " ") for m in re.finditer(r"^\s*([0-9a-f]+):\s+(.*)$", out, re.M)}
def crc(old, value, size):
    c = old
    for b in (value & ((1 << 8 * size) - 1)).to_bytes(size, "little"):
        c ^= b
        for _ in range(8): c = c >> 1 ^ (0xedb88320 if c & 1 else 0)
    return c
STATE = 0x7000000000
class Machine:
    def __init__(s): s.r, s.m, s.steps = {i: 0 for i in range(31)}, {}, 0; s.r[28] = STATE
    def load(s, a, n):
        out = bytearray()
        for i in range(a, a + n):
            if i in s.m: out.append(s.m[i])
            elif 0x10000 <= i < 0x20000: out.append(guest[i - 0x10000])
            elif s.at <= i < s.at + len(s.code): out.append(s.code[i - s.at])
            else: out.append(0)
        return int.from_bytes(out, "little")
    def store(s, a, v, n):
        for i, b in enumerate((v & ((1 << 8 * n) - 1)).to_bytes(n, "little")): s.m[a + i] = b
    def get(s, x):
        x = x.strip()
        if x in ("xzr", "wzr"): return 0
        if x[0] == "#": return int(x[1:], 0) & M
        v = s.r[int(x[1:])]; return v & 0xffffffff if x[0] == "w" else v
    def put(s, x, v):
        if x not in ("xzr", "wzr"): s.r[int(x[1:])] = v & (0xffffffff if x[0] == "w" else M)
    def run(s, func, stop):
        """Until an instruction that 'stop' names. Returns it and how many ran."""
        s.at, s.code, pc = funcs[func]; code = s.lines = cache.setdefault(func, listing(s.at, s.code)); n = 0
        while True:
            l = code[pc]; op, _, a = l.partition(" "); a = a.strip(); n += 1; pc += 4
            for name, pattern in stop.items():
                if re.fullmatch(pattern, l): return name, n
            assert n < 20000
            p = [q.strip() for q in re.split(r",\s*(?![^\[]*\])", a)]
            size = 8 if p[0][0] == "x" else 4
            if op in ("ldrh", "ldrb"): size = 2 if op == "ldrh" else 1
            if op in ("ldr", "ldrh", "ldrb", "str", "ldur", "stur"):
                if "[" not in a: s.put(p[0], s.load(int(p[1].lstrip("#"), 16), size)); continue
                b, *off = [q.strip() for q in re.search(r"\[(.*)\]", a)[1].split(",")]; base = s.get(b) if b != "sp" else 0x6000000000
                addr = base + (s.get(off[0]) if off else 0)
                if len(p) == 3: s.put(b, base + s.get(p[2]))
                s.put(p[0], s.load(addr, size)) if op[0] == "l" else s.store(addr, s.get(p[0]), size)
            elif op in ("ldadd", "ldaddal", "ldaddl", "ldadda", "stadd", "staddl"):
                addr = s.get(re.search(r"\[(\w+)\]", a)[1]); old = s.load(addr, size); s.store(addr, old + s.get(p[0]), size)
                if op.startswith("ld"): s.put(p[1], old)
            elif op == "mov": s.put(p[0], s.get(p[1]))
            elif op == "movk": k = int(p[2].split("#")[1]) if len(p) > 2 else 0; s.put(p[0], s.get(p[0]) & ~(0xffff << k) | int(p[1][1:], 0) << k)
            elif op in ("adr", "adrp"): s.put(p[0], int(p[1].lstrip("#"), 16))
            elif op in ("add", "sub", "orr"):
                x, y = s.get(p[1]), s.get(p[2])
                if len(p) > 3: assert p[3].startswith("lsl #"), l; y <<= int(p[3][5:])
                s.put(p[0], x + y if op == "add" else x - y if op == "sub" else x | y)
            elif op.startswith("crc32") and op[5] in "xwhb": s.put(p[0], crc(s.get(p[1]), s.get(p[2]), {"x": 8, "w": 4, "h": 2, "b": 1}[op[5]]))
            elif op in ("cbz", "cbnz"):
                if (s.get(p[0]) == 0) == (op == "cbz"): pc = int(p[1].lstrip("#"), 16)
            elif op in ("tbz", "tbnz"):
                if ((s.get(p[0]) >> int(p[1][1:], 0) & 1) == 0) == (op == "tbz"): pc = int(p[2].lstrip("#"), 16)
            elif op == "b": pc = int(a.lstrip("#"), 16)
            elif op == "nop": pass
            else: raise SystemExit(f"unknown at {pc - 4:#x}: {l}\n" + "\n".join(f"{k:x} {v}" for k, v in code.items() if abs(k - pc) < 80))
cache = {}
changed = {"changed": r"mrs x0, FPCR"}   # leaves, to have the code removed
def entry(func, body): return changed | {"body": body}
for func, body, parts in ((0x10200, r"mov w\d+, #0x1111", (0, 4, 14, 100, 300)), (0x10600, r"cset x\d+, hs", (1, 3, 8))):
    m = Machine(); m.store(count, 1, 4)
    print(hex(func), len(funcs[func][1]) // 4, "ARM instructions")
    first = m.run(func, entry(func, body)); again = m.run(func, entry(func, body))
    print("  first time", first, "again", again)
    assert first[0] == again[0] == "body" and again[1] < 25 < first[1]
    for part in parts:                                     # code changed at each place, and the number counted
        guest[func - 0x10000 + part] ^= 0x40
        assert m.run(func, entry(func, body))[0] == "body"      # not told: not looked at
        m.store(count, m.load(count, 4) + 1, 4)
        for _ in range(3): assert m.run(func, entry(func, body))[0] == "changed", hex(part)   # nor by a second thread
        guest[func - 0x10000 + part] ^= 0x40
        assert m.run(func, entry(func, body))[0] == "body"      # the old code is back
        m.store(count, m.load(count, 4) + 1, 4)
        n = m.run(func, entry(func, body)); assert n[0] == "body" and n[1] > 25
        assert m.run(func, entry(func, body)) == again
# A jump to another function is compared each time.
m = Machine(); m.store(count, 1, 4); body = r"mov w\d+, #0x4444"
assert m.run(0x10800, entry(0x10800, body))[0] == "body"
guest[0x80c] ^= 1
assert m.run(0x10800, entry(0x10800, body))[0] == "changed"; guest[0x80c] ^= 1
# Mono's two places count.
for func, body in ((0x18000, r"str x\d+, \[x8, #0x8\]"), (0x18100, r"ldr x\d+, \[x8, #0x30\]")):
    m = Machine(); m.store(count, 7, 4)
    print(hex(func), m.run(func, entry(func, body))); assert m.load(count, 4) == 8
print("code check ok")
