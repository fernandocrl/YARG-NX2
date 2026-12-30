#!/usr/bin/env python3
"""Lists the DLLs that YARG's own x86-64 files import and that neither the game
nor the card's Windows folder has.  check_imports.py <YARG folder> <system32>"""
import pathlib, struct, sys

def imports(path):
    d = path.read_bytes()
    if d[:2] != b"MZ": return None, []
    pe = struct.unpack_from("<I", d, 0x3C)[0]
    machine, count = struct.unpack_from("<HH", d, pe + 4)
    opt = pe + 24
    if struct.unpack_from("<H", d, opt)[0] != 0x20B: return machine, []
    if struct.unpack_from("<I", d, opt + 112 + 14 * 8)[0]: return machine, []   # .NET
    sections = [struct.unpack_from("<IIII", d, opt + struct.unpack_from("<H", d, pe + 20)[0] + 40 * i + 8) for i in range(count)]
    def off(rva):
        for vs, va, rs, ro in sections:
            if va <= rva < va + max(vs, rs): return ro + rva - va
    def name(rva):
        o = off(rva); return d[o:d.index(b"\0", o)].decode().lower()
    out = []
    for directory, size, field in ((1, 20, 12), (13, 32, 4)):
        rva = struct.unpack_from("<I", d, opt + 112 + directory * 8)[0]
        o = off(rva) if rva else None
        while o and struct.unpack_from("<I", d, o + field)[0]:
            out.append((name(struct.unpack_from("<I", d, o + field)[0]), directory == 13)); o += size
    return machine, out

game, system = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
have = {p.name.lower() for p in system.iterdir()}
own = {p.name.lower() for p in game.rglob("*.dll")}
missing = {}
files = 0
for p in sorted([*game.rglob("*.dll"), *game.rglob("*.exe")]):
    machine, names = imports(p)
    if not names: continue
    files += 1
    print(f"{p.name}: {machine:#x}, {len(names)} DLLs")
    for n, delayed in names:
        if n not in have and n not in own and not n.startswith(("api-ms-", "ext-ms-")):
            missing.setdefault(n, []).append(p.name + (" (delayed)" if delayed else ""))
print(files, "native files;", len(have), "files in system32")
for n, users in sorted(missing.items()): print("MISSING", n, "for", ", ".join(users))
if not missing: print("no DLL is missing")
