#!/usr/bin/env python3
"""Lists instructions in the card's ARM64 Windows files that a Switch 2 game
process may not run: SVC, and MRS of registers other than the counter EL0 has.
    check_dlls.py <system32>"""
import collections, pathlib, struct, sys
NAMES = {0x5F02: "CNTVCT_EL0", 0x5F01: "CNTPCT_EL0", 0x5F00: "CNTFRQ_EL0", 0x5801: "CTR_EL0", 0x5807: "DCZID_EL0",
         0x5A20: "FPCR", 0x5A21: "FPSR", 0x5A10: "NZCV", 0x5E82: "TPIDR_EL0", 0x5E83: "TPIDRRO_EL0"}
USUAL = {"FPCR", "FPSR", "NZCV", "CNTPCT_EL0", "CNTFRQ_EL0", "TPIDR_EL0", "TPIDRRO_EL0"}
for p in sorted(pathlib.Path(sys.argv[1]).iterdir()):
    if not p.is_file(): continue
    d = p.read_bytes()
    if d[:2] != b"MZ": continue
    pe = struct.unpack_from("<I", d, 0x3C)[0]
    machine, count = struct.unpack_from("<HH", d, pe + 4)
    if machine == 0x14C: continue
    table = pe + 24 + struct.unpack_from("<H", d, pe + 20)[0]
    seen = collections.Counter()
    for i in range(count):
        size, start = struct.unpack_from("<II", d, table + 40 * i + 16)
        if not struct.unpack_from("<I", d, table + 40 * i + 36)[0] & 0x20000000: continue
        for (w,) in struct.iter_unpack("<I", d[start:start + size // 4 * 4]):
            if w & 0xFFF00000 == 0xD5300000:
                r = w >> 5 & 0x7FFF
                name = NAMES.get(r) or (f"ID register {r:#x}" if r & 0x7F80 == 0x4000 else None)
                if name and name not in USUAL: seen[name] += 1
            elif w & 0xFFE0001F == 0xD4000001: seen[f"svc {w >> 5 & 0xFFFF:#x}"] += 1
    if seen: print(p.name, hex(machine), dict(seen))
