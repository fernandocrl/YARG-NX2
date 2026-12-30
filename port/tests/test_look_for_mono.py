#!/usr/bin/env python3
"""Runs the translator's search for Mono on real files.   test_look_for_mono.py <patched FEX source> <mono dll> <other dll>..."""
import pathlib, re, struct, subprocess, sys, tempfile
src = open(f"{sys.argv[1]}/Source/Windows/Common/InvalidationTracker.cpp").read()
body = re.search(r"void InvalidationTracker::LookForMono.*?\n}\n", src, re.S)[0]
top = r'''
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <initializer_list>
#include <sys/mman.h>
#define FEX_CONFIG_OPT(name, option) struct { int operator()() const { return 1000; } operator bool() const { return true; } } name
static uint64_t Reserve_, Patched_; static int Detected, Marks;
namespace FEXCore::Allocator { void HorizonMark(const char* t, uint64_t v) { ++Marks; printf("  %s %#lx\n", t, v); } }
struct Context { void MarkMonoCodeWriters(uint64_t a, uint64_t b) { Reserve_ = a; Patched_ = b; } void MarkMonoDetected() { ++Detected; } };
struct InvalidationTracker { Context CTX; std::atomic<bool> MonoFound {false}; std::atomic<uint32_t> LargeCodeTold {0}; std::atomic<uint64_t> LargeCodeLast {0}; bool MonoBackpatcherDetectionPending {}; uint64_t MonoBase {}, MonoEnd {};
  void LookForMono(uint64_t, uint64_t); };
'''
end = r'''
int main(int c, char** v) {
  for (int i = 1; i < c; ++i) for (int whole = 0; whole < 2; ++whole) {
    FILE* f = fopen(v[i], "rb"); uint32_t h[4]; assert(f && fread(h, 4, 3, f) == 3);  /* image size, .text, its end */
    auto* m = (uint8_t*)mmap(0, h[0], PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0); assert(fread(m, 1, h[0], f) == h[0]); fclose(f);
    mprotect(m, h[0], PROT_READ);
    InvalidationTracker t; Detected = Marks = 0; uint64_t base = (uint64_t)m;
    printf("%s, %s\n", v[i], whole ? "whole file" : ".text");
    for (int again = 0; again < 20; ++again) t.LookForMono(whole ? base : base + h[1], whole ? base + h[0] : base + h[2]);
    if (i == 1) assert(Detected == 1 && Reserve_ == base + 0x6d8d0 && Patched_ == base + 0x4ca32e && t.MonoBase == base && Marks == 1);
    else assert(!Detected && Marks <= 2);
    t.MonoFound = false; Detected = 0; t.LookForMono(base + h[1], base + h[1] + 0x3000); assert(!Detected);
    munmap(m, h[0]);
  }
  puts("look for mono ok");
}
'''
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d); (d / "t.cpp").write_text(top + body + end); files = []
    for n, name in enumerate(sys.argv[2:]):
        f = open(name, "rb").read(); p = struct.unpack_from("<I", f, 60)[0]; size, heads = struct.unpack_from("<I", f, p + 80)[0], struct.unpack_from("<I", f, p + 84)[0]
        m = bytearray(size); m[:heads] = f[:heads]; o = p + 24 + struct.unpack_from("<H", f, p + 20)[0]; text = None
        for s in range(struct.unpack_from("<H", f, p + 6)[0]):
            vs, va, rs, ro = struct.unpack_from("<4I", f, o + 40 * s + 8); m[va:va + min(vs, rs)] = f[ro:ro + min(vs, rs)]
            text = text or (va, va + vs)
        (d / f"{n}.img").write_bytes(struct.pack("<3I", size, *text) + bytes(m[:size])); files.append(str(d / f"{n}.img"))
    subprocess.run(["clang++", "-std=c++20", "-w", "-g", "-fsanitize=address,undefined", str(d / "t.cpp"), "-o", str(d / "t")], check=True)
    sys.exit(subprocess.run([str(d / "t"), *files]).returncode)
