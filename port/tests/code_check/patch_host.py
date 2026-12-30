#!/usr/bin/env python3
"""Makes FEX's CodeSizeValidation write the ARM code for a few made-up Mono functions.   patch_host.py <copy of the FEX source>"""
import sys
def edit(path, *pairs):
    path = f"{sys.argv[1]}/{path}"; s = open(path).read()
    for a, b in pairs: assert s.count(a) == 1, (path, a); s = s.replace(a, b)
    open(path, "w").write(s)
edit("FEXCore/Source/Interface/Core/Frontend.cpp", ("""#if defined(FEX_HORIZON) || defined(FEX_HORIZON_CACHE_TEST)
      if (BlockIt->BlockStatus""", """#if 1
      if (BlockIt->BlockStatus"""))
edit("FEXCore/Source/Interface/Core/Core.cpp", (
"  // Release the IR\n  Thread->OpDispatcher->DelayedDisownBuffer();\n",
"""  if (FILE* Out = fopen("code.bin", "ab")) {
    const uint64_t Head[] = {GuestRIP, reinterpret_cast<uint64_t>(CompiledCode.BlockBegin), CompiledCode.Size, reinterpret_cast<uint64_t>(CodeChecks.load()),
                             reinterpret_cast<uint64_t>(CompiledCode.EntryPoints[GuestRIP])};
    fwrite(Head, 1, sizeof(Head), Out); fwrite(CompiledCode.BlockBegin, 1, CompiledCode.Size, Out); fclose(Out);
  }
  // Release the IR
  Thread->OpDispatcher->DelayedDisownBuffer();
"""))
p = f"{sys.argv[1]}/FEXCore/include/FEXCore/Utils/AllocatorHooks.h"; s = open(p).read()
if "#ifndef _WIN32\nnamespace FEXCore::Allocator {\ninline void ClearCallRetStack" not in s:
    open(p, "w").write(s + "\n#ifndef _WIN32\nnamespace FEXCore::Allocator {\ninline void ClearCallRetStack(void* Ptr, size_t Size) { __builtin_memset(Ptr, 0, Size); }\n}\n#endif\n")
edit("Source/Tools/CodeSizeValidation/Main.cpp", (
'  FEXCore::Config::Set(FEXCore::Config::CONFIG_MAXINST, "1");\n', '  FEXCore::Config::Set(FEXCore::Config::CONFIG_MAXINST, "5000");\n'), (
"static bool TestInstructions(FEXCore::Context::Context* CTX, FEXCore::Core::InternalThreadState* Thread, const char* UpdatedInstructionCountsPath) {\n",
"""static bool TestInstructions(FEXCore::Context::Context* CTX, FEXCore::Core::InternalThreadState* Thread, const char* UpdatedInstructionCountsPath) {
  if (FILE* In = fopen("guest.bin", "rb")) {
    fread(reinterpret_cast<void*>(0x10000), 1, 0x10000, In); fclose(In);
    CTX->MarkMonoDetected();
    CTX->MarkMonoCodeWriters(0x18000, 0x18100);
    for (uint64_t RIP = 0x10000; RIP < 0x18200; RIP += 0x100) {
      if (*reinterpret_cast<uint8_t*>(RIP)) CTX->CompileRIPCount(Thread, RIP, 5000);
    }
    return true;
  }
"""))
p = f"{sys.argv[1]}/Source/Tools/CodeSizeValidation/Main.cpp"; s = open(p).read()
open(p, "w").write(s + "\nnamespace FEXCore::Allocator {\nvoid HorizonMark(const char*, unsigned long);\nvoid HorizonMark(const char*, unsigned long) {}\n}\n")
