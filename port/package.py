#!/usr/bin/env python3
"""Makes the two release files.   package.py <work folder> <output folder>

YARG-NX2-<version>.zip          the SD card folder
YARG-NX2-<version>-source.zip   this folder, with the licences of what it changes
README.md, SHA256SUMS.txt

The Windows files come from autorun-horizon-dlls, without NVIDIA's PhysX, whose licence is not a
free one, and without the files for 32-bit programs (see KEEP32). YARG's files do not come at all: the user
puts an official YARG build into drive_c/YARG."""
import hashlib, json, pathlib, re, shutil, sys, zipfile

here = pathlib.Path(__file__).resolve().parent
work, out = map(pathlib.Path, sys.argv[1:])
version = re.search(r'#define YARG_NX2_VERSION "([^"]+)"', (here / "apply.py").read_text())[1]
FOLDER = "switch/yarg-nx2"
WHEN = (2026, 12, 29, 0, 0, 0)  # the same files make the same archive

build, wine = work / "build-switch2", work / "autorun"
nx, switch2 = work / "devkitpro/libounce", work / "devkitpro/portlibs/switch2"
portlibs = work / "devkitpro/portlibs/switch"
have = set(re.findall(r'"([^"]+)",', (build / "horizon_dll_features.h").read_text()))
source = work / "dlls/switch/wine"
manifest = json.loads((source / "horizon-dlls/manifest.json").read_text())
for f in manifest["files"]:
    for need in f.get("requires", {}).get("features", []):
        assert need in have, f"{f['name']} needs {need}, which this runtime does not have"
nvidia = {f"{f['path']}/{f['name']}" for f in manifest["files"] if "NVIDIA" in f["license"]}

# YARG is a 64-bit program, so of the files for 32-bit ones only these come: the port looks for them when it
# starts (horizon_dlls_ready). Microsoft Defender reported seven of the others as Trojan:Win32/Posilod.CA!cl
# (29 December 2026): believed to be a false alarm, not proven.
KEEP32 = {f"drive_c/windows/syswow64/{n}.dll" for n in ("ntdll", "kernel32", "kernelbase")}
only32 = {f"{f['path']}/{f['name']}" for f in manifest["files"] if f["arch"] == "i386"}
assert KEEP32 <= only32 and nvidia <= only32

card, licences = {}, {}  # name in the archive: file or bytes
def add(where, name, data):
    assert name not in where, name
    where[name] = data
def comment(path):
    """The licence in the comment that a library's header starts with."""
    text = path.read_text(errors="replace"); return text[text.index("/*"):text.index("*/") + 3].encode()

for f in sorted(source.rglob("*")):
    name = f.relative_to(source).as_posix()
    if f.is_file() and name not in only32 - KEEP32 and name != "drive_c/windows/system32/libarm64ecfex.dll": add(card, name, f)
add(card, "wine-nx-runtime.nro", build / "wine-nx-runtime.nro")
# The port's own FEX, which needs no CPU exceptions (build-fex.sh).
add(card, "drive_c/windows/system32/libarm64ecfex.dll", work / "build-fex-nx2/Bin/libarm64ecfex.dll")
for folder, pattern, targets in (("nls", "*.nls", ["share/wine/nls"]),
                                 ("fonts", "*.ttf", ["share/wine/fonts", "drive_c/windows/fonts"])):
    files = sorted((wine / folder).glob(pattern)); assert files, folder
    for target in targets:
        for f in files: add(card, f"{target}/{f.name}", f)
add(card, "config/settings.json", (json.dumps({"verbose-log": True, "windows-through-opengl": True,
    "reopen-the-launcher-on-exit": False, "display-devices": True, "core-balancing": True}, indent=2) + "\n").encode())
for f in sorted((here / "card/YARG").iterdir()): add(card, f"drive_c/YARG/{f.name}", f)
# YARG scans Setlists under the folder that -download-location names.
add(card, "drive_c/YARG-Songs/Setlists/put songs here.txt", b"Put your songs here, each song in its own folder. See README.md.\r\n")
add(card, "drive_c/YARG-Songs/Venues/put venues here.txt", b"Put YARG venue files here, if you have any. The folder may stay empty.\r\n")

for f in sorted((work / "dlls/LICENSES").iterdir()): add(licences, f.name, f)
for name, f in {"Wine-LGPL-2.1.txt": wine / "COPYING.LIB", "Autorun-LICENSE.txt": wine / "LICENSE", "Autorun-NOTICES.md": wine / "NOTICES.md",
                "Wine-AUTHORS.txt": wine / "AUTHORS", "Box64-MIT.txt": wine / "horizon-wine/vendor/box64/LICENSE",
                "FFmpeg-LGPL-2.1.txt": wine / "horizon-wine/vendor/ffmpeg/COPYING.LGPLv2.1",
                "libkaihen-ISC.txt": work / "kaihen/libkaihen/LICENSE", "OunceVK-Mesa.rst": switch2 / "share/licenses/ouncevk/mesa-license.rst",
                "OunceVK-zlib.txt": switch2 / "share/licenses/ouncevk/zlib-license.txt", "curl.txt": here / "licenses/curl.txt",
                "SDL2-zlib.txt": comment(portlibs / "include/SDL2/SDL.h"), "HarfBuzz.txt": comment(portlibs / "include/harfbuzz/hb.h"),
                "Expat-MIT.txt": comment(portlibs / "include/expat.h")}.items(): add(licences, name, f)
for f in sorted((nx / "licenses").iterdir()): add(licences, f"libounce-{f.name}", f)
for f in sorted((portlibs / "licenses").glob("*/*")): add(licences, f"{f.parent.name}-{f.stem}.txt", f)
for name, f in licences.items(): add(card, f"licenses/{name}", f)

def data(f): return f if isinstance(f, bytes) else f.read_bytes()
def write(path, files, folders=()):
    path.unlink(missing_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for name in sorted([*files, *folders]):
            info = zipfile.ZipInfo(name, WHEN); info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o40755 << 16 | 0x10) if name.endswith("/") else (0o100755 if name.endswith(".sh") else 0o100644) << 16
            z.writestr(info, b"" if name.endswith("/") else data(files[name]))
    print(f"{path.name}: {len(files)} files, {path.stat().st_size / 2**20:.0f} MB")

out.mkdir(parents=True, exist_ok=True)
readme = next(f for f in (here / "README.md", here.parent / "README.md") if f.exists())  # beside port/ in the source zip
write(out / f"YARG-NX2-{version}.zip", {"README.md": readme, **{f"{FOLDER}/{n}": f for n, f in card.items()}})

top = f"YARG-NX2-{version}-source"
mine = {f"{top}/port/{f.relative_to(here).as_posix()}": f for f in here.rglob("*")
        if f.is_file() and "__pycache__" not in f.parts and f != readme}
theirs = {"Autorun-LICENSE.txt": wine / "LICENSE", "Autorun-NOTICES.md": wine / "NOTICES.md", "Wine-AUTHORS.txt": wine / "AUTHORS",
          "FEX-MIT.txt": work / "fex/LICENSE", "libkaihen-ISC.txt": work / "kaihen/libkaihen/LICENSE"}
write(out / f"{top}.zip", {f"{top}/README.md": readme, f"{top}/LICENSE": wine / "COPYING.LIB", **mine,
                           **{f"{top}/licenses/{n}": f for n, f in theirs.items()}})
shutil.copyfile(readme, out / "README.md")
names = [f"YARG-NX2-{version}.zip", f"{top}.zip", "README.md"]
(out / "SHA256SUMS.txt").write_text("".join(f"{hashlib.sha256((out / n).read_bytes()).hexdigest()}  {n}\n" for n in names), newline="\n")
