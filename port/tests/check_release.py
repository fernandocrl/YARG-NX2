#!/usr/bin/env python3
"""Checks the release files.   check_release.py <output folder> <official YARG Windows zip> [<personal word>...]

No file of YARG, by content or by name; no secrets or personal paths; the old card folder only where it
names a place in Autorun's repositories; author and version in the NRO; whole archives and sums."""
import hashlib, pathlib, re, struct, sys, zipfile
out, yarg = map(pathlib.Path, sys.argv[1:3]); bad = []
def check(ok, text):
    print("ok  " if ok else "FAIL", text); ok or bad.append(text)

with zipfile.ZipFile(yarg) as z:
    theirs = {hashlib.sha256(z.read(i)).hexdigest(): i.filename for i in z.infolist() if i.file_size}
release, source = (next(p for p in out.glob("YARG-NX2-*.zip") if p.stem.endswith("-source") == s) for s in (False, True))
NAMES = re.compile(r"(^|/)(YARG\.exe|YARG_Data(/|$)|MonoBleedingEdge|UnityPlayer|UnityCrashHandler|StreamingAssets|boot\.config|globalgamemanagers|Assembly-CSharp|mono-2\.0-bdwgc|baselib\.dll)", re.I)
WASTE = re.compile(r"\.(log|map|steps|last|elf|o|a|pdb|pem|pfx|key|db|bin|ini)$|(^|/)(\.env|\.git|__pycache__|scores|profiles|crash|logs)(/|$)|crash-reader\.nro|yarg-trace\.nso|if .* does not open", re.I)
PERSONAL = re.compile(rb"/home/(?!runner/|davem/)\w+/|[A-Za-z]:\\+Users\\+[A-Z]|/mnt/[a-z]/(?!Users/PC/)|@(?:gmail\.com|hotmail|outlook)"
                      + b"".join(b"|(?i:" + re.escape(w.encode()) + b")(?!crl)" for w in sys.argv[3:]))  # not ours: the machines that built llvm-mingw, devkitPro and Autorun
SECRET = re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----\s+[A-Za-z0-9+/]{40}|gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{40}|sk-ant-[a-z0-9]{4}|AKIA[0-9A-Z]{16}")
OLD = re.compile(rb"switch(?:/|\\+)wine(?![\w-])[ -~]{0,60}|s\0w\0i\0t\0c\0h\0[/\\]\0w\0i\0n\0e\0")
for path in (release, source):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        check(z.testzip() is None and len(set(n.lower() for n in names)) == len(names), f"{path.name}: whole, {len(names)} names")
        check(not [n for n in names if NAMES.search(n)], f"no file named like YARG's {[n for n in names if NAMES.search(n)][:5]}")
        waste = [n for n in names if WASTE.search(n) and "/tests/" not in n]
        check(not waste, f"no logs, build output, scores or keys {waste[:5]}")
        same, personal, secret, old = [], [], [], {}
        for n in names:
            d = z.read(n)
            if d and (t := theirs.get(hashlib.sha256(d).hexdigest())): same.append((n, t))
            if "/licenses/" not in n and (m := PERSONAL.search(d.replace(b"Fernando Martins", b""))): personal.append((n, m.string[max(0, m.start() - 20):m.end() + 40]))
            if SECRET.search(d): secret.append(n)
            for m in OLD.finditer(d): old.setdefault(n, set()).add(m[0].decode(errors="replace"))
        check(not same, f"no file with the bytes of one of YARG's {len(theirs)} {same[:5]}")
        check(not personal, f"no personal paths or addresses {personal[:5]}")
        check(not secret, f"no secrets {secret[:5]}")
        if path == release:
            nro = next(n for n in names if n.endswith("wine-nx-runtime.nro")); d = z.read(nro)
            size = struct.unpack_from("<I", d, 0x18)[0]; assert d[0x10:0x14] == b"NRO0" and d[size:size + 4] == b"ASET"
            at, length = struct.unpack_from("<QQ", d, size + 0x18); nacp = d[size + at:size + at + length]
            text = lambda o, n: nacp[o:o + n].split(b"\0")[0].decode()
            print("     NRO:", {"name": text(0, 0x200), "author": text(0x200, 0x100), "version": text(0x3060, 0x10)})
            check(text(0x200, 0x100) == "fernandocrl" and text(0x3060, 0x10) == "0.1", "author fernandocrl, version 0.1")
            def i386(b): p = struct.unpack_from("<I", b, 60)[0] if b[:2] == b"MZ" else 0; return p and b[p:p + 6] == b"PE\0\0\x4c\1"
            bits32 = sorted(n.split("drive_c/")[1] for n in names if i386(z.read(n)) or "/syswow64/" in n)
            check(bits32 == [f"windows/syswow64/{n}.dll" for n in ("kernel32", "kernelbase", "ntdll")], f"32-bit files {bits32[:5]}")
            allowed = {"README.md", nro, next(n for n in names if n.endswith("horizon-dlls/manifest.json"))}
            check(set(old) <= allowed, f"the old folder's name is in {sorted(old)}")
            remote = re.compile(rb"(main|compressed)/switch/wine/|\0/?switch/wine(/|/%s/%s)?\0|/switch/wine/%s/%s")
            stray = [m[0] for m in re.finditer(rb"[ -~]{0,40}switch(?:/|\\+)wine(?![\w-])[ -~]{0,60}", d)
                     if not re.search(rb"(main|compressed)/switch/wine/|^/?switch/wine/?$|^/switch/wine/%s/%s$", m[0])]
            check(not stray, f"no path to it on the card in the NRO {stray[:5]}")
            check(b"sdmc:/switch/yarg-nx2/drive_c/YARG/YARG.exe" in d, "the NRO starts switch/yarg-nx2/drive_c/YARG/YARG.exe")
            print("     in drive_c/YARG and YARG-Songs:", [n.split("drive_c/")[1] for n in names if "drive_c/YARG" in n])
        else: print("     old folder's name in:", sorted(old))
sums = [l.split("  ") for l in (out / "SHA256SUMS.txt").read_text().splitlines()]
check(len(sums) == 3 and all(hashlib.sha256((out / n).read_bytes()).hexdigest() == h for h, n in sums), "SHA256SUMS.txt")
readme = (out / "README.md").read_bytes()
check(all(zipfile.ZipFile(p).read(n) == readme for p, n in ((release, "README.md"), (source, f"{source.stem}/README.md"))), "one README.md in all three places")
sys.exit(f"{len(bad)} failed" if bad else 0)
