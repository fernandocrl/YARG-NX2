#!/usr/bin/env python3
"""Lets FEX run where a program gets no CPU exceptions.   apply.py <FEX source with Autorun's horizon.patch>

FEX uses faults for six things, each done another way here:
  pausing a thread       a call out of the translated code instead of a trap instruction
  call-return stack      a check of one address bit instead of guard pages
  code buffer full       a check of the space left instead of a guard page
  unaligned ordered use  a plain access and a barrier instead of an access that must be aligned
  lookup tables          memory committed before its use instead of by the fault
  clearing another       zeros written to the call-return stack instead of unmapping it
    thread's stack

It also reads the timer that Horizon lets a program read in the one place that horizon.patch
leaves, a static constructor, and tells the runtime's log how far the start has come.
"""
import os
import sys
from pathlib import Path

root, count = Path(sys.argv[1]), 0

def edit(path, *pairs):
    global count
    file = root / path
    text = file.read_text()
    for old, new in pairs:
        if text.count(old) != 1: sys.exit(f"{path}: found {text.count(old)} times, expected once:\n{old}")
        text = text.replace(old, new)
        count += 1
    file.write_text(text)

edit("FEXCore/include/FEXCore/Core/CoreState.h", (
"""  uint64_t SynchronousExceptionHandler {};
""", """  uint64_t SynchronousExceptionHandler {};
  // Horizon: where a thread asked to pause goes, with the address it was at in TMP1.
  uint64_t SuspendPointHandler {};
  // Horizon: where the call-return stack starts over when it runs out at either end.
  uint64_t CallRetStackDefault {};
"""))

edit("FEXCore/include/FEXCore/Debug/InternalThreadState.h", (
"""  void* CallRetStackBase {};
""", """  void* CallRetStackBase {};
#ifdef FEX_HORIZON
  // What was allocated for it, which is more: the stack is aligned within.
  void* CallRetStackAllocation {};
#endif
"""))

edit("FEXCore/Source/Interface/Core/ArchHelpers/Arm64Emitter.h", (
"""#include <CodeEmitter/Emitter.h>
""", """#include <CodeEmitter/Emitter.h>
#include <FEXCore/Core/CoreState.h>
#include <FEXCore/Debug/InternalThreadState.h>
"""), (
"""protected:
  FEXCore::Context::ContextImpl* EmitterCTX;
""", """  // The call-return stack is the upper half of an aligned block twice its size, so the bit
  // of its size is set in every address in it and clear just outside, at either end. It
  // starts over there. Preserves the flags and the temporaries.
  void CheckCallRetStack() {
#ifdef FEX_HORIZON
    constexpr size_t StackSize = FEXCore::Core::InternalThreadState::CALLRET_STACK_SIZE;
    static_assert((StackSize & (StackSize - 1)) == 0);
    ARMEmitter::ForwardLabel Inside;
    (void)tbnz(REG_CALLRET_SP, __builtin_ctzll(StackSize), &Inside);
    ldr(REG_CALLRET_SP, STATE, offsetof(FEXCore::Core::CpuStateFrame, Pointers.CallRetStackDefault));
    (void)Bind(&Inside);
#endif
  }

  void PushCallRetStack(ARMEmitter::XRegister GuestReturn, ARMEmitter::XRegister HostReturn) {
#ifdef FEX_HORIZON
    sub(ARMEmitter::Size::i64Bit, REG_CALLRET_SP, REG_CALLRET_SP, 0x10);
    CheckCallRetStack();
    stp<ARMEmitter::IndexType::OFFSET>(GuestReturn, HostReturn, REG_CALLRET_SP);
#else
    stp<ARMEmitter::IndexType::PRE>(GuestReturn, HostReturn, REG_CALLRET_SP, -0x10);
#endif
  }

protected:
  FEXCore::Context::ContextImpl* EmitterCTX;
"""))

edit("FEXCore/Source/Interface/Core/Dispatcher/Dispatcher.cpp", (
"""  add(ARMEmitter::Size::i64Bit, REG_CALLRET_SP, REG_CALLRET_SP, 0x10);
""", """  add(ARMEmitter::Size::i64Bit, REG_CALLRET_SP, REG_CALLRET_SP, 0x10);
  CheckCallRetStack();
"""), (
"""    stp<ARMEmitter::IndexType::PRE>(ARMEmitter::XReg::zr, ARMEmitter::XReg::zr, REG_CALLRET_SP, -0x10);
""", """    PushCallRetStack(ARMEmitter::XReg::zr, ARMEmitter::XReg::zr);
"""))

push = "stp<ARMEmitter::IndexType::PRE>(%s, REG_CALLRET_SP, -0x10);\n"
edit("FEXCore/Source/Interface/Core/JIT/BranchOps.cpp",
    # The deeper indented ones first, as the others are found within them.
    *[("\n" + " " * indent + push % args, "\n" + " " * indent + "PushCallRetStack(%s);\n" % args)
      for indent, args in ((10, "CallReturnAddressReg, TMP1"), (10, "ARMEmitter::XReg::zr, ARMEmitter::XReg::zr"),
                           (8, "CallReturnAddressReg, TMP1"), (8, "ARMEmitter::XReg::zr, ARMEmitter::XReg::zr"))],
    ("""      ldp<ARMEmitter::IndexType::POST>(TMP1, TMP2, REG_CALLRET_SP, 0x10);
""", """      ldp<ARMEmitter::IndexType::POST>(TMP1, TMP2, REG_CALLRET_SP, 0x10);
      CheckCallRetStack();
"""))

edit("FEXCore/Source/Interface/Core/JIT/JIT.cpp", (
"""  brk(SuspendMagic);
""", """#ifdef FEX_HORIZON
  adr(TMP1, 0u); // This instruction, which tells the handler where in the program this is.
  ldr(TMP2, STATE, offsetof(FEXCore::Core::CpuStateFrame, Pointers.SuspendPointHandler));
  br(TMP2);
#else
  brk(SuspendMagic);
#endif
"""), (
"""  static constexpr uint16_t SuspendMagic {0xCAFE};
""", """  [[maybe_unused]] static constexpr uint16_t SuspendMagic {0xCAFE};
"""), (
"""  const uint32_t DesiredBufferRange = AlignUp(FEXCore::Utils::FEX_PAGE_SIZE * 2 + SSACount * SSANodeMultiplier, FEXCore::Utils::FEX_PAGE_SIZE);
""", """#ifdef FEX_HORIZON
  // What is always left when an operation starts; none emits nearly that much.
  static constexpr size_t EmitReserve = 0x4000;
#else
  static constexpr size_t EmitReserve = 0;
#endif
  const uint32_t DesiredBufferRange =
    AlignUp(FEXCore::Utils::FEX_PAGE_SIZE * 2 + EmitReserve + SSACount * SSANodeMultiplier, FEXCore::Utils::FEX_PAGE_SIZE);
"""), (
"""  SetBuffer(TempCodeBuffer, UsableBufferRange);
""", """  SetBuffer(TempCodeBuffer, UsableBufferRange);

  // Starts over with a larger buffer unless this many bytes and the reserve still fit.
  const auto EnsureSpace = [&]([[maybe_unused]] size_t Bytes) {
#ifdef FEX_HORIZON
    if (GetCursorOffset() + Bytes + EmitReserve > UsableBufferRange) {
      FEXCore::UncheckedLongJump::LongJump(ThreadState->RestartJump, FEXCore::ToUnderlying(RestartOptions::Control::NeedsLargerJITSpace));
    }
#endif
  };
"""), (
"""    auto BlockStartHostCode = GetCursorAddress<uint8_t*>();
    {
""", """    EnsureSpace(0);
    auto BlockStartHostCode = GetCursorAddress<uint8_t*>();
    {
"""), (
"""    for (auto [CodeNode, IROp] : IR->GetCode(BlockNode)) {
      switch (IROp->Op) {
""", """    for (auto [CodeNode, IROp] : IR->GetCode(BlockNode)) {
      EnsureSpace(0);
      switch (IROp->Op) {
"""), (
"""    // Align as 64-bit atomics are used on the HostCode field.
    Align(8);

    ARMEmitter::ForwardLabel l_DoLink;
""", """    EnsureSpace(0);
    // Align as 64-bit atomics are used on the HostCode field.
    Align(8);

    ARMEmitter::ForwardLabel l_DoLink;
"""), (
"""  const auto JITRIPEntriesBegin = JITBlockTailLocation + sizeof(JITBlockTail);
""", """  EnsureSpace(sizeof(JITBlockTail) + DebugData->GuestOpcodes.size() * 2 * (sizeof(uint64_t) + 1));

  const auto JITRIPEntriesBegin = JITBlockTailLocation + sizeof(JITBlockTail);
"""))

edit("FEXCore/Source/Interface/Core/JIT/MemoryOps.cpp", (
"""  if (CTX->HostFeatures.SupportsTSOImm9 && Op->Class == IR::RegClass::GPR) {
    const auto Dst = GetReg(Node);
""", """#ifdef FEX_HORIZON
  // Ordered loads must be aligned, and nothing can fix one up after it faulted. This is
  // what they would be changed to then.
  if (Op->Class == IR::RegClass::GPR && OpSize != IR::OpSize::i8Bit) {
    const auto Dst = GetReg(Node);
    switch (OpSize) {
    case IR::OpSize::i16Bit: ldrh(Dst.W(), MemReg); break;
    case IR::OpSize::i32Bit: ldr(Dst.W(), MemReg); break;
    case IR::OpSize::i64Bit: ldr(Dst.X(), MemReg); break;
    default: LOGMAN_MSG_A_FMT("Unhandled LoadMemTSO size: {}", OpSize); break;
    }
    dmb(ARMEmitter::BarrierScope::ISHLD);
    return;
  }
#endif

  if (CTX->HostFeatures.SupportsTSOImm9 && Op->Class == IR::RegClass::GPR) {
    const auto Dst = GetReg(Node);
"""), (
"""  if (CTX->HostFeatures.SupportsTSOImm9 && Op->Class == IR::RegClass::GPR) {
    const auto Src = GetZeroableReg(Op->Value);
""", """#ifdef FEX_HORIZON
  if (Op->Class == IR::RegClass::GPR && OpSize != IR::OpSize::i8Bit) {
    const auto Src = GetZeroableReg(Op->Value);
    dmb(ARMEmitter::BarrierScope::ISH);
    switch (OpSize) {
    case IR::OpSize::i16Bit: strh(Src.W(), MemReg); break;
    case IR::OpSize::i32Bit: str(Src.W(), MemReg); break;
    case IR::OpSize::i64Bit: str(Src.X(), MemReg); break;
    default: LOGMAN_MSG_A_FMT("Unhandled StoreMemTSO size: {}", OpSize); break;
    }
    return;
  }
#endif

  if (CTX->HostFeatures.SupportsTSOImm9 && Op->Class == IR::RegClass::GPR) {
    const auto Src = GetZeroableReg(Op->Value);
"""))

edit("Source/Windows/Common/CallRetStack.h", (
"""  // Allocate the call-ret stack with guard pages on both sides
""", """#ifdef FEX_HORIZON
  // The upper half of a block aligned to its size, see Arm64Emitter::CheckCallRetStack
  constexpr size_t StackSize = FEXCore::Core::InternalThreadState::CALLRET_STACK_SIZE;
  Thread->CallRetStackAllocation = ::VirtualAlloc(nullptr, StackSize * 4, MEM_RESERVE | MEM_TOP_DOWN, PAGE_NOACCESS);
  const uint64_t Block = (reinterpret_cast<uint64_t>(Thread->CallRetStackAllocation) + StackSize * 2 - 1) & ~uint64_t(StackSize * 2 - 1);
  Thread->CallRetStackBase = reinterpret_cast<void*>(Block + StackSize);
  if (!Thread->CallRetStackAllocation || !::VirtualAlloc(Thread->CallRetStackBase, StackSize, MEM_COMMIT, PAGE_READWRITE)) {
    ERROR_AND_DIE_FMT("No memory for the call-return stack");
  }
  Thread->CurrentFrame->State.callret_sp = GetInfoThread(Thread).DefaultLocation;
  Thread->CurrentFrame->Pointers.CallRetStackDefault = Thread->CurrentFrame->State.callret_sp;
  return;
#endif
  // Allocate the call-ret stack with guard pages on both sides
"""), (
"""  auto CallRetStackInfo = GetInfoThread(Thread);
  ::VirtualFree(""", """#ifdef FEX_HORIZON
  ::VirtualFree(Thread->CallRetStackAllocation, 0, MEM_RELEASE);
  return;
#endif
  auto CallRetStackInfo = GetInfoThread(Thread);
  ::VirtualFree("""))

pairs = lambda regs, base: "".join(f"  stp {a}, {b}, [sp, #{base + i * step:#x}]\n"
                                   for step, group in [regs] for i, (a, b) in enumerate(group))
gprs = pairs((16, [(f"x{i}", f"x{i + 1}") for i in range(0, 30, 2)]), 0x8)
fprs = pairs((32, [(f"q{i}", f"q{i + 1}") for i in range(0, 32, 2)]), 0x110)
edit("Source/Windows/ARM64EC/Module.S", (
"""  ldr x17, [x17, #0x20] // ChpeV2CpuAreaInfo->SuspendDoorbell
  ldr w17, [x17]
  cbnz w17, ExitFunctionSuspendPoint
""", """#ifndef FEX_HORIZON // Native code is stopped at its next system call there, translated code at its next block.
  ldr x17, [x17, #0x20] // ChpeV2CpuAreaInfo->SuspendDoorbell
  ldr w17, [x17]
  cbnz w17, ExitFunctionSuspendPoint
#endif
"""), (
"""  // This table will contain all of the possible SVC #x instructions that we might need.
""", """#ifdef FEX_HORIZON
  // Translated code comes here when asked to pause, with where it was in x10 (TMP1). Hands
  // HandleSuspendPoint the registers as an exception would, in an ARM64_NT_CONTEXT.
.balign 16
.global SuspendPointHandler
SuspendPointHandler:
  sub sp, sp, #0x390
""" + gprs + """  str x30, [sp, #0xf8]
  str x10, [sp, #0x108] // Pc
  mrs x11, nzcv
  mov w12, #0x7
  movk w12, #0x40, lsl 16 // CONTEXT_ARM64_FULL
  stp w12, w11, [sp]
  add x11, sp, #0x390
  str x11, [sp, #0x100] // Sp
""" + fprs + """  mrs x11, fpcr
  mrs x12, fpsr
  str w11, [sp, #0x310]
  str w12, [sp, #0x314]
  and x11, x11, #~6 // NEP + AH, as in ExitFunctionEC
  msr fpcr, x11
  mov x0, sp
  bl "#HandleSuspendPoint"
  brk #1 // It does not return.
#endif

  // This table will contain all of the possible SVC #x instructions that we might need.
"""))

edit("Source/Windows/ARM64EC/Module.cpp", (
"""extern void* ExitFunctionSuspendResumePoint;
""", """extern void* ExitFunctionSuspendResumePoint;
#ifdef FEX_HORIZON
extern void* SuspendPointHandler;
#endif
"""), (
"""// Returns true if exception dispatch should be halted and the execution context restored to NativeContext
""", """#ifdef FEX_HORIZON
// The end of SuspendPointHandler in Module.S: what the exception from a doorbell check leads to
// elsewhere. NtContinue is where the thread waits, with the program's registers.
extern "C" [[noreturn]] void HandleSuspendPoint(ARM64_NT_CONTEXT* NativeContext) {
  static_assert(sizeof(ARM64_NT_CONTEXT) == 0x390 && offsetof(ARM64_NT_CONTEXT, Pc) == 0x108 && offsetof(ARM64_NT_CONTEXT, Fpcr) == 0x310);
  const auto CPUArea = GetCPUArea();
  {
    ScopedCallbackDisable guard;
    auto Thread = CPUArea.ThreadState();
    Exception::ReconstructThreadState(Thread, *NativeContext);
    *NativeContext = Exception::StoreStateToPackedECContext(Thread, NativeContext->Fpcr, NativeContext->Fpsr);
    CPUArea.Area->InSimulation = 0;
    *CPUArea.Area->SuspendDoorbell = 0;
  }
  NtContinueNative(NativeContext, false);
  ERROR_AND_DIE_FMT("Could not go on after a pause");
}
#endif

// Returns true if exception dispatch should be halted and the execution context restored to NativeContext
"""), (
"""  CPUArea.StateFrame() = Thread->CurrentFrame;
""", """#ifdef FEX_HORIZON
  Thread->CurrentFrame->Pointers.SuspendPointHandler = reinterpret_cast<uintptr_t>(&SuspendPointHandler);
#endif
  CPUArea.StateFrame() = Thread->CurrentFrame;
"""))

# CNTVCT_EL0 traps on Horizon. This one is read before anything else in FEX runs.
edit("FEXCore/Source/Interface/Core/JIT/JIT.cpp", (
"""#include <FEXCore/Utils/Profiler.h>
""", """#include <FEXCore/Utils/Profiler.h>
#include <FEXCore/Utils/SpinWaitLock.h>
"""), (
"""static std::atomic<uint64_t> RNGState {static_cast<uint64_t>(__builtin_readcyclecounter())};
""", """#ifdef FEX_HORIZON
static std::atomic<uint64_t> RNGState {FEXCore::Utils::SpinWaitLock::GetCycleCounter()};
#else
static std::atomic<uint64_t> RNGState {static_cast<uint64_t>(__builtin_readcyclecounter())};
#endif
"""))

# Lines in the runtime's log.
edit("FEXCore/include/FEXCore/Utils/Horizon.h", (
"""bool HorizonInitialize();
""", """bool HorizonInitialize();
// A line in the runtime's log, with a number.
void HorizonMark(const char* Text, uint64_t Value = 0);
"""))
edit("Source/Windows/Common/Horizon.cpp", (
"""bool HorizonAttachThread() {
""", """void HorizonMark(const char* Text, uint64_t Value) {
  wine_nx_fex_mark Args {reinterpret_cast<uintptr_t>(Text), Value};
  Call(WINE_NX_FEX_MARK, &Args);
}

bool HorizonAttachThread() {
"""))
edit("Source/Windows/Common/CRT/CRT.cpp", (
"""extern "C" {
__attribute__((section(".CRT$FEXA")))""", """extern "C" {
extern IMAGE_DOS_HEADER __ImageBase;
__attribute__((section(".CRT$FEXA")))"""), (
"""      (**It)(Args...);
""", """#ifdef FEX_HORIZON
      FEXCore::Allocator::HorizonMark("start-up function at", reinterpret_cast<uintptr_t>(*It) - reinterpret_cast<uintptr_t>(&__ImageBase));
#endif
      (**It)(Args...);
"""))
# The program's first blocks, then each time their number doubles.
edit("FEXCore/Source/Interface/Core/Core.cpp", (
"""#include <FEXCore/Utils/Event.h>
""", """#include <FEXCore/Utils/Event.h>
#ifdef FEX_HORIZON
#include <FEXCore/Utils/Horizon.h>
#endif
"""), (
"""  Thread->FrontendDecoder->SetupDecodeInstructionsAtEntry(Thread, GuestRIP, MaxInst);

""", """#ifdef FEX_HORIZON
  static std::atomic<uint64_t> Blocks {};
  if (const uint64_t Block = ++Blocks; Block <= 24 || !(Block & (Block - 1)) || !(Block % 1024)) {
    Allocator::HorizonMark("translated blocks", Block);
    Allocator::HorizonMark("  the last at", GuestRIP);
  }
#endif

  Thread->FrontendDecoder->SetupDecodeInstructionsAtEntry(Thread, GuestRIP, MaxInst);

"""))
mark = lambda text, value="": f'  FEXCore::Allocator::HorizonMark("{text}"{value});\n'
horizon = lambda text: "#ifdef FEX_HORIZON\n" + text + "#endif\n"
edit("Source/Windows/ARM64EC/Module.cpp", (
"""  FEX::Windows::SetupThreadHandlers();
  const auto ExecutablePath""", horizon(mark("start-up functions done")) + """  FEX::Windows::SetupThreadHandlers();
  const auto ExecutablePath"""), (
"""  FEXCore::Config::ReloadMetaLayer();
  FEX::Windows::Logging::Init();
""", horizon(mark("configuration read")) + """  FEXCore::Config::ReloadMetaLayer();
  FEX::Windows::Logging::Init();
"""), (
"""  CTX->SetSignalDelegator(SignalDelegator.get());
""", horizon(mark("context created")) + """  CTX->SetSignalDelegator(SignalDelegator.get());
"""), (
"""  Exception::HandlerConfig.emplace(*CTX);
""", horizon(mark("core ready")) + """  Exception::HandlerConfig.emplace(*CTX);
"""), (
"""  FEX_CONFIG_OPT(ProfileStats, PROFILESTATS);
""", horizon(mark("process ready")) + """  FEX_CONFIG_OPT(ProfileStats, PROFILESTATS);
"""), (
"""  auto* Thread = CTX->CreateThread();
""", horizon(mark("thread starts")) + """  auto* Thread = CTX->CreateThread();
"""), (
"""  CPUArea.StateFrame() = Thread->CurrentFrame;
""", """  CPUArea.StateFrame() = Thread->CurrentFrame;
""" + horizon(mark("thread ready, dispatcher at", ", Thread->CurrentFrame->Pointers.DispatcherLoopTopEnterEC"))))
# The lookup tables are reserved, and a fault commits what is used of them. Here L1 is
# committed whole and L2 as it is handed out; both are cleared by writing zeros. At the
# reserved size, a committed table of L2 pages would take 128 MB for each thread.
edit("FEXCore/Source/Interface/Core/Core.cpp", (
"""  Config.VirtualMemSize = WineNX::FEX::LookupAddressSpace(Config.Is64BitMode());
""", """#ifdef FEX_HORIZON
  Config.VirtualMemSize = 1ULL << 28; // L2 finds pages by a hash, so this need not cover the addresses.
#else
  Config.VirtualMemSize = WineNX::FEX::LookupAddressSpace(Config.Is64BitMode());
#endif
"""))
edit("FEXCore/Source/Interface/Core/LookupCache.cpp", (
"""#include "Interface/Core/LookupCache.h"

namespace FEXCore {
""", """#include "Interface/Core/LookupCache.h"

#include <cstring>

namespace FEXCore {
#ifdef FEX_HORIZON
void LookupCache::Commit(uintptr_t Address, size_t Size) {
  if (!::VirtualAlloc(reinterpret_cast<void*>(Address), Size, MEM_COMMIT, PAGE_READWRITE)) {
    ERROR_AND_DIE_FMT("No memory for the lookup cache");
  }
}
#endif

"""), (
"""  VirtualMemSize = ctx->Config.VirtualMemSize;

""", """  VirtualMemSize = ctx->Config.VirtualMemSize;

#ifdef FEX_HORIZON
  Commit(L1Pointer, MAX_L1_SIZE);
  if (!DisableL2Cache()) {
    Commit(PagePointer, PageMemory - PagePointer);
  }
#endif

"""), (
"""  // PagePointer and PageMemory are sequential with each other. Clear both at once.
  FEXCore::Allocator::VirtualDontNeed(reinterpret_cast<void*>(PagePointer),
                                      ctx->Config.VirtualMemSize / FEXCore::Utils::FEX_PAGE_SIZE * 8 + CODE_SIZE, false);
""", """  // PagePointer and PageMemory are sequential with each other. Clear both at once.
#ifdef FEX_HORIZON
  if (!DisableL2Cache()) {
    memset(reinterpret_cast<void*>(PagePointer), 0, PageMemory - PagePointer + AllocateOffset);
  }
#else
  FEXCore::Allocator::VirtualDontNeed(reinterpret_cast<void*>(PagePointer),
                                      ctx->Config.VirtualMemSize / FEXCore::Utils::FEX_PAGE_SIZE * 8 + CODE_SIZE, false);
#endif
"""), (
"""  FEXCore::Allocator::VirtualDontNeed(reinterpret_cast<void*>(PagePointer), TotalCacheSize, false);
""", """#ifdef FEX_HORIZON
  if (!DisableL2Cache()) {
    memset(reinterpret_cast<void*>(PagePointer), 0, PageMemory - PagePointer + AllocateOffset);
  }
  memset(reinterpret_cast<void*>(L1Pointer), 0, MAX_L1_SIZE);
#else
  FEXCore::Allocator::VirtualDontNeed(reinterpret_cast<void*>(PagePointer), TotalCacheSize, false);
#endif
"""))
edit("FEXCore/Source/Interface/Core/LookupCache.h", (
"""          FEXCore::Allocator::VirtualDontNeed(reinterpret_cast<void*>(L1Pointer), CurrentL1Entries * sizeof(LookupCacheEntry), false);
""", """#ifdef FEX_HORIZON
          memset(reinterpret_cast<void*>(L1Pointer), 0, CurrentL1Entries * sizeof(LookupCacheEntry));
#else
          FEXCore::Allocator::VirtualDontNeed(reinterpret_cast<void*>(L1Pointer), CurrentL1Entries * sizeof(LookupCacheEntry), false);
#endif
"""), (
"""          FEXCore::Allocator::VirtualDontNeed(FirstZeroL1Entry, ZeroMemorySize, false);
""", """#ifdef FEX_HORIZON
          memset(static_cast<void*>(FirstZeroL1Entry), 0, ZeroMemorySize);
#else
          FEXCore::Allocator::VirtualDontNeed(FirstZeroL1Entry, ZeroMemorySize, false);
#endif
"""), (
"""    AllocateOffset = NewEnd;
    return PageMemory + NewBase;
""", """#ifdef FEX_HORIZON
    if (NewEnd > CommittedOffset) {
      Commit(PageMemory + NewBase, SIZE_PER_PAGE);
      CommittedOffset = NewEnd;
    }
#endif
    AllocateOffset = NewEnd;
    return PageMemory + NewBase;
"""), (
"""  size_t AllocateOffset {};
""", """  size_t AllocateOffset {};
#ifdef FEX_HORIZON
  static void Commit(uintptr_t Address, size_t Size);
  size_t CommittedOffset {}; // Of PageMemory
#endif
"""))

# Another thread's call-return stack is cleared while it may be in use. Unmapping it for a
# moment needs a fault to recover from; without the guest's half, an entry matches nothing.
edit("FEXCore/include/FEXCore/Utils/AllocatorHooks.h", (
"""inline bool VirtualProtect(void* Ptr, size_t Size, ProtectOptions options) {
  DWORD prot {PAGE_NOACCESS};
""", """#ifdef FEX_HORIZON
inline void ClearCallRetStack(void* Ptr, size_t Size) {
  auto* Entries = static_cast<volatile uint64_t*>(Ptr);
  for (size_t i = 0; i < Size / sizeof(uint64_t); i += 2) {
    Entries[i] = 0;
  }
}
#else
inline void ClearCallRetStack(void* Ptr, size_t Size) {
  VirtualDontNeed(Ptr, Size);
}
#endif

inline bool VirtualProtect(void* Ptr, size_t Size, ProtectOptions options) {
  DWORD prot {PAGE_NOACCESS};
"""))
clear = "Allocator::VirtualDontNeed(%s->CallRetStackBase, FEXCore::Core::InternalThreadState::CALLRET_STACK_SIZE);\n"
edit("FEXCore/Source/Interface/Core/Core.cpp", *[
    (before + clear % "Thread", before + clear.replace("VirtualDontNeed", "ClearCallRetStack") % "Thread")
    for before in ("  }\n  ", "by the frontend\n    ")])
edit("FEXCore/Source/Interface/Core/JIT/JIT.cpp", (
clear % "ThreadState", clear.replace("VirtualDontNeed", "ClearCallRetStack") % "ThreadState"), (
# The writable side is a buffer that is copied when published, so what follows the code
# (the block's address and size, for finding where a thread is) has to be published too.
"""  ClearICache(CodeBegin, CodeOnlySize);
""", """#ifdef FEX_HORIZON
  ClearICache(CodeData.BlockBegin, CodeData.Size);
#else
  ClearICache(CodeBegin, CodeOnlySize);
#endif
"""))

# The way into the program's code and out of the translator, for the first few.
edit("FEXCore/Source/Interface/Core/Core.cpp", (
"""  static_cast<ContextImpl*>(Thread->CTX)->SyscallHandler->PreCompile();

  // Invalidate might take a unique lock on this, to guarantee that during invalidation no code gets compiled
  auto lk = GuardSignalDeferringSection<std::shared_lock>(CodeInvalidationMutex, Thread);

  // Is the code in the cache?
""", """#ifdef FEX_HORIZON
  static std::atomic<uint64_t> Requests {};
  const bool Marked = Requests.load(std::memory_order_relaxed) < 24 && ++Requests <= 24;
  if (Marked) {
    Allocator::HorizonMark("the program goes to", GuestRIP);
  }
#endif
  static_cast<ContextImpl*>(Thread->CTX)->SyscallHandler->PreCompile();

  // Invalidate might take a unique lock on this, to guarantee that during invalidation no code gets compiled
  auto lk = GuardSignalDeferringSection<std::shared_lock>(CodeInvalidationMutex, Thread);

  // Is the code in the cache?
"""), (
"""  Thread->FrontendDecoder->ValidateDisownedOrFree();
  Thread->OpDispatcher->ValidateDisownedOrFree();

  return (uintptr_t)CodePtr;
""", """  Thread->FrontendDecoder->ValidateDisownedOrFree();
  Thread->OpDispatcher->ValidateDisownedOrFree();

#ifdef FEX_HORIZON
  if (Marked) {
    Allocator::HorizonMark("  translated to", reinterpret_cast<uintptr_t>(CodePtr));
  }
#endif
  return (uintptr_t)CodePtr;
"""))
# Each step into the program's code, tried and named before it is taken: the console says
# nothing when one of them ends the program.
edit("Source/Windows/ARM64EC/Module.S", (
"""  str lr, [sp, #-8]! // Push return address to stack, this will be popped by the x86 RET instr.

enter_jit:
""", """  str lr, [sp, #-8]! // Push return address to stack, this will be popped by the x86 RET instr.

enter_jit:
#ifdef FEX_HORIZON
  adrp x16, EnterTracesLeft
  ldr w17, [x16, #:lo12:EnterTracesLeft]
  cbz w17, enter_jit_traced
  sub w17, w17, #1
  str w17, [x16, #:lo12:EnterTracesLeft]
  mov x16, sp // Only 8-byte aligned after the push.
  sub x17, x16, #0x1a0
  and x17, x17, #~15
  mov sp, x17
  stp x0, x1, [sp]
  stp x2, x3, [sp, #0x10]
  stp x4, x5, [sp, #0x20]
  stp x6, x7, [sp, #0x30]
  stp x8, x9, [sp, #0x40]
  stp x10, x11, [sp, #0x50]
  stp x12, x15, [sp, #0x60]
  stp x16, x30, [sp, #0x70]
  stp q0, q1, [sp, #0x80]
  stp q2, q3, [sp, #0xa0]
  stp q4, q5, [sp, #0xc0]
  stp q6, q7, [sp, #0xe0]
  stp q8, q9, [sp, #0x100]
  stp q10, q11, [sp, #0x120]
  stp q12, q13, [sp, #0x140]
  stp q14, q15, [sp, #0x160]
  mov x0, x9
  bl "#TraceEnterX64"
  ldp q0, q1, [sp, #0x80]
  ldp q2, q3, [sp, #0xa0]
  ldp q4, q5, [sp, #0xc0]
  ldp q6, q7, [sp, #0xe0]
  ldp q8, q9, [sp, #0x100]
  ldp q10, q11, [sp, #0x120]
  ldp q12, q13, [sp, #0x140]
  ldp q14, q15, [sp, #0x160]
  ldp x0, x1, [sp]
  ldp x2, x3, [sp, #0x10]
  ldp x4, x5, [sp, #0x20]
  ldp x6, x7, [sp, #0x30]
  ldp x8, x9, [sp, #0x40]
  ldp x10, x11, [sp, #0x50]
  ldp x12, x15, [sp, #0x60]
  ldp x16, x30, [sp, #0x70]
  mov sp, x16
enter_jit_traced:
#endif
"""),)
edit("Source/Windows/ARM64EC/Module.cpp", (
"""// Returns true if exception dispatch should be halted and the execution context restored to NativeContext
bool ResetToConsistentStateImpl(""", """#ifdef FEX_HORIZON
extern "C" uint32_t EnterTracesLeft;
uint32_t EnterTracesLeft = 12;

// Reads all that DispatcherLoopTopEnterEC does on its way to CompileBlock.
extern "C" void TraceEnterX64(uint64_t Target) {
  using FEXCore::Allocator::HorizonMark;
  static bool Checked = false;
  HorizonMark("into x64 code at", Target);
  if (Checked) return;
  Checked = true;

  const auto Read = [](uint64_t Address) { return *reinterpret_cast<volatile uint64_t*>(Address); };
  const auto CPUArea = GetCPUArea();
  const uint64_t Entry = CPUArea.DispatcherLoopTopEnterEC();
  HorizonMark("  dispatcher entry", Entry);
  HorizonMark("    executable side holds", Read(Entry & ~7ULL));
  HorizonMark("    writable side holds", Read(reinterpret_cast<uint64_t>(FEXCore::Allocator::HorizonWritableAddress(reinterpret_cast<void*>(Entry & ~7ULL)))));
  const auto Frame = CPUArea.StateFrame();
  HorizonMark("  thread state", reinterpret_cast<uint64_t>(Frame));
  const uint64_t Rip = Frame->State.rip;
  *const_cast<volatile uint64_t*>(&Frame->State.rip) = Rip;
  const uint64_t Stack = CPUArea.EmulatorStackBase();
  HorizonMark("  emulator stack", Stack);
  *reinterpret_cast<volatile uint64_t*>(Stack - 16) = 0;
  *reinterpret_cast<volatile uint64_t*>(CPUArea.EmulatorStackLimit()) = 0;
  HorizonMark("  call-return stack", Frame->State.callret_sp);
  HorizonMark("    holds", Read(Frame->State.callret_sp) | Read(Frame->State.callret_sp + 8));
  const uint64_t Map = Read(Read(reinterpret_cast<uint64_t>(NtCurrentTeb()) + 0x60) + 0x368);
  HorizonMark("  map of ARM code", Map);
  HorizonMark("    holds", Read(Map + (Target >> 18) * 8));
  HorizonMark("  x64 code there is", Read(Target & ~7ULL));
  HorizonMark("  all of it can be read");
}

// Runs two instructions from the memory that translated code goes to.
static void TestGeneratedCode() {
  using FEXCore::Allocator::HorizonMark;
  void* Code = FEXCore::Allocator::HorizonAllocateJit(0x1000);
  HorizonMark("test of generated code at", reinterpret_cast<uint64_t>(Code));
  if (!Code) return;
  const uint32_t Instructions[] = {0x52824680, 0xd65f03c0}; // mov w0, #0x1234; ret
  memcpy(FEXCore::Allocator::HorizonWritableAddress(Code), Instructions, sizeof(Instructions));
  FEXCore::Allocator::HorizonFlushICache(Code, sizeof(Instructions));
  HorizonMark("  published, reads as", *static_cast<volatile uint64_t*>(Code));
  register uint64_t Result asm("x0") = 0;
  asm volatile("blr %[Code]" : "+r"(Result) : [Code] "r"(Code) : "x30", "memory", "cc");
  const uint64_t Returned = Result;
  HorizonMark("  ran, 0x1234 expected", Returned);
  FEXCore::Allocator::HorizonFreeJit(Code);
}
#endif

// Returns true if exception dispatch should be halted and the execution context restored to NativeContext
bool ResetToConsistentStateImpl("""), (
"""  CPUArea.ThreadState() = Thread;
  CPUArea.Area->SuspendDoorbell = reinterpret_cast<ULONG*>(&Thread->CurrentFrame->SuspendDoorbell);
  return STATUS_SUCCESS;
""", """  CPUArea.ThreadState() = Thread;
  CPUArea.Area->SuspendDoorbell = reinterpret_cast<ULONG*>(&Thread->CurrentFrame->SuspendDoorbell);
#ifdef FEX_HORIZON
  static bool Tested = false; // ThreadCreationMutex is held.
  if (!Tested) {
    Tested = true;
    TestGeneratedCode();
    FEXCore::Allocator::HorizonMark("thread start-up done");
  }
#endif
  return STATUS_SUCCESS;
"""))
# A branch forward is completed once its target is known. The unfinished instruction is only
# on the writable side then: the executable side is a copy made later, and still zeros.
edit("CodeEmitter/CodeEmitter/Emitter.h", *[
    (f"      uint32_t InstMask = {mask};\n      uint32_t Offset = static_cast<uint32_t>(Imm) & {offset};\n      uint32_t Inst = *Instruction & ",
     f"      uint32_t InstMask = {mask};\n      uint32_t Offset = static_cast<uint32_t>(Imm) & {offset};\n      uint32_t Inst = *WritableAddress(Instruction) & ")
    for mask, offset in (("0x3FF'FFFF", "InstMask"), ("0x3FFF", "InstMask"), ("0x7'FFFF", "InstMask"))], *[
    (f"      {shift}uint32_t InstMask = 0b11 << 29 | 0b1111'1111'1111'1111'111 << 5;\n      uint32_t Offset = static_cast<uint32_t>(Imm) & 0x3F'FFFF;\n      uint32_t Inst = *Instruction & ",
     f"      {shift}uint32_t InstMask = 0b11 << 29 | 0b1111'1111'1111'1111'111 << 5;\n      uint32_t Offset = static_cast<uint32_t>(Imm) & 0x3F'FFFF;\n      uint32_t Inst = *WritableAddress(Instruction) & ")
    for shift in ("Imm >>= 12;\n      ", "}\n      ")], (
"      ARMEmitter::Register DestReg(Instructions[0]);\n", "      ARMEmitter::Register DestReg(*WritableAddress(&Instructions[0]));\n"))
# YARG crashed as a thread ended after the code store had started over at 512 MB: that can
# release the old store, and its code. Start over later, and never release one: the threads
# that slept since then keep the old one in nearly every run anyway.
edit("FEXCore/Source/Interface/Core/Core.cpp", (
"    SetCodeCacheLimit(WineNX::FEX::CodeCacheLimit(Config.Is64BitMode()));\n",
"    SetCodeCacheLimit(1536ULL * 1024 * 1024);\n"))
edit("FEXCore/Source/Interface/Core/SharedCodeBufferManager.cpp", (
"""  Latest = Buffer;

  OnCodeBufferAllocated(Buffer);
""", """  if (Latest) {
    FEXCore::Allocator::HorizonMark("the code store starts over, in MB", Latest->TotalAllocationSize() >> 20);
    new fextl::shared_ptr<CodeBuffer>(Latest); // never released
  }
  Latest = Buffer;

  OnCodeBufferAllocated(Buffer);
"""), (
"#include <FEXCore/Utils/AllocatorHooks.h>\n", "#include <FEXCore/Utils/AllocatorHooks.h>\n#include <FEXCore/Utils/Horizon.h>\n"))
# FEX_COMPARE=each builds the way that tests 1 to 25 ran, for comparison.
if os.environ.get("FEX_COMPARE") != "each":
    # Code on pages that may change (all of what Mono makes) was compared before every instruction.
    # Compare a whole decoded block when it is entered: it has no way in but its start, and a program
    # that changes its own code does so in a call, which ends the block.
    edit("FEXCore/Source/Interface/Core/Core.cpp", (
"""      uint64_t BlockInstructionsLength {};
      for (size_t i = 0; i < InstsInBlock; ++i) {
""", """      uint64_t BlockInstructionsLength {};
      uint64_t ValidatedLength {};
      for (size_t i = 0; i < InstsInBlock; ++i) {
"""), (
"""        if (Config.SMCChecks == FEXCore::Config::CONFIG_SMC_FULL || Block.ForceFullSMCDetection) {
""", """        if ((Config.SMCChecks == FEXCore::Config::CONFIG_SMC_FULL || Block.ForceFullSMCDetection) &&
            BlockInstructionsLength + DecodedInfo->InstSize > ValidatedLength) {
          // The length has eight bits. A longer block is compared again where the last comparison ended.
          const uint8_t CheckLength = std::min<uint64_t>(Block.Size - BlockInstructionsLength, 248);
          ValidatedLength = BlockInstructionsLength + CheckLength;
"""), (
"crc32(ExistingCodePtr, DecodedInfo->InstSize);", "crc32(ExistingCodePtr, CheckLength);"), (
"(int64_t)ExistingCodePtr, DecodedInfo->InstSize) :", "(int64_t)ExistingCodePtr, CheckLength) :"), (
"_ValidateCode(CRC, InstAddressReg, DecodedInfo->InstSize);", "_ValidateCode(CRC, InstAddressReg, CheckLength);"))
# Test 36: the comparison above took about a fifth of the main thread's time. Mono makes new code only in
# memory from mono_code_manager_reserve_align, and changes a call in finished code only in
# mono_arch_patch_callsite. Each of them counts up a number. A function is compared as a whole when it is
# entered and the number is another than at its last comparison, and not within: a call ends it. Jumps to other
# functions are changed elsewhere (see IsBranchMonoTailcall) and are still compared each time.
# Only with the very Mono of YARG 0.15.0, whose bytes at the two places are looked at.
if os.environ.get("FEX_COMPARE") is None:
    edit("FEXCore/include/FEXCore/Core/Context.h", (
"  FEX_DEFAULT_VISIBILITY virtual void MarkMonoBackpatcherBlock(uint64_t BlockEntry) = 0;\n",
"""  FEX_DEFAULT_VISIBILITY virtual void MarkMonoBackpatcherBlock(uint64_t BlockEntry) = 0;
  // Where Mono takes memory for code, and where it has changed a call.
  FEX_DEFAULT_VISIBILITY virtual void MarkMonoCodeWriters(uint64_t Reserve, uint64_t Patched) = 0;
"""))
    edit("FEXCore/Source/Interface/Context/Context.h", (
"  void MarkMonoBackpatcherBlock(uint64_t BlockEntry) override;\n",
"""  void MarkMonoBackpatcherBlock(uint64_t BlockEntry) override;
  void MarkMonoCodeWriters(uint64_t Reserve, uint64_t Patched) override;
  uint32_t* NewCodeCheck();
"""), (
"  std::atomic<uint64_t> MonoBackpatcherBlock;\n",
"""  std::atomic<uint64_t> MonoBackpatcherBlock;
  uint64_t MonoCodeWriters[2] {};
  // [0] counts the changes of code; the others hold its value at a function's last comparison.
  static constexpr uint32_t CodeCheckCount = 1U << 20;
  uint32_t* CodeCheckTable {};
  std::atomic<uint32_t*> CodeChecks {};
  std::atomic<uint32_t> CodeChecksUsed {1};
"""))
    edit("FEXCore/Source/Interface/Core/Frontend.h", (
"    bool ForceFullSMCDetection {};\n", "    bool ForceFullSMCDetection {};\n    bool MonoTailcall {};\n"))
    edit("FEXCore/Source/Interface/Core/Frontend.cpp", (
"""          if (CTX->AreMonoHacksActive() && IsBranchMonoTailcall(BlockIt->NumInstructions)) {
            BlockIt->ForceFullSMCDetection = true;
""", """          if (CTX->AreMonoHacksActive() && IsBranchMonoTailcall(BlockIt->NumInstructions)) {
            BlockIt->ForceFullSMCDetection = true;
            BlockIt->MonoTailcall = true;
"""))
    edit("FEXCore/Source/Interface/Core/Core.cpp", (
"  // Initialize the CPU core signal handlers & DispatcherConfig\n",
"""  CodeCheckTable = static_cast<uint32_t*>(FEXCore::Allocator::VirtualAlloc(CodeCheckCount * sizeof(uint32_t)));
  if (CodeCheckTable == reinterpret_cast<uint32_t*>(~0ULL)) CodeCheckTable = nullptr;

  // Initialize the CPU core signal handlers & DispatcherConfig
"""), (
"void ContextImpl::RemoveCustomIREntrypoint(", """void ContextImpl::MarkMonoCodeWriters(uint64_t Reserve, uint64_t Patched) {
  // Made with the context: this is called with locks held that new memory needs.
  auto* Checks = CodeCheckTable;
  if (!Checks || CodeChecks.load()) return;
  Checks[0] = 1;
  MonoCodeWriters[0] = Reserve;
  MonoCodeWriters[1] = Patched;
  CodeChecks.store(Checks, std::memory_order_release);
}

uint32_t* ContextImpl::NewCodeCheck() {
  auto* Checks = CodeChecks.load(std::memory_order_acquire);
  if (!Checks || CodeChecksUsed.load(std::memory_order_relaxed) >= CodeCheckCount) return nullptr;
  const auto Index = CodeChecksUsed.fetch_add(1, std::memory_order_relaxed);
  return Index < CodeCheckCount ? &Checks[Index] : nullptr;
}

void ContextImpl::RemoveCustomIREntrypoint("""), (
"""    for (size_t j = 0; j < CodeBlocks.size(); ++j) {
      const auto& Block = CodeBlocks[j];
""", """    // Where this function's last comparison is noted, or null for the old way.
    uint32_t* CodeCheck {};
    const bool OnlyEntry = std::all_of(CodeBlocks.begin(), CodeBlocks.end(),
                                       [&](const auto& B) { return !B.IsEntryPoint || B.Entry == GuestRIP; });
    if (OnlyEntry && AreMonoHacksActive() && !WantsDiskCachePatching && Config.SMCChecks != FEXCore::Config::CONFIG_SMC_FULL) {
      for (const auto& B : CodeBlocks) {
        if (B.ForceFullSMCDetection && !B.MonoTailcall && B.NumInstructions) {
          CodeCheck = NewCodeCheck();
          break;
        }
      }
    }

    for (size_t j = 0; j < CodeBlocks.size(); ++j) {
      const auto& Block = CodeBlocks[j];
"""), (
"        if ((Config.SMCChecks == FEXCore::Config::CONFIG_SMC_FULL || Block.ForceFullSMCDetection) &&\n",
"""        if (InstAddress == MonoCodeWriters[0] || InstAddress == MonoCodeWriters[1]) {
          auto* OD = Thread->OpDispatcher.get();
          OD->_AtomicFetchAdd(IR::OpSize::i32Bit, OD->Constant(1), OD->Constant(reinterpret_cast<uint64_t>(CodeChecks.load())));
        }

        if (CodeCheck && Block.Entry == GuestRIP && i == 0) {
          auto* OD = Thread->OpDispatcher.get();
          const auto Load = [&](uint32_t* From) {
            return OD->_LoadMemGPR(IR::OpSize::i32Bit, OD->Constant(reinterpret_cast<uint64_t>(From)), IR::OpSize::i32Bit);
          };
          uint32_t* Changes = CodeChecks.load();

          auto Known = Load(CodeCheck);
          auto Cond = OD->CondJump(OD->_Sub(IR::OpSize::i32Bit, Load(Changes), Known));
          auto EntryBlock = OD->GetCurrentBlock();
          auto CompareBlock = OD->CreateNewCodeBlockAtEnd();
          OD->SetTrueJumpTarget(Cond, CompareBlock);
          auto BodyBlock = OD->CreateNewCodeBlockAfter(EntryBlock);
          OD->SetFalseJumpTarget(Cond, BodyBlock);

          OD->SetCurrentCodeBlock(CompareBlock);
          OD->StartNewBlock();
          auto Now = Load(Changes);
          IR::Ref Changed {};
          for (const auto& B : CodeBlocks) {
            if (!B.ForceFullSMCDetection || B.MonoTailcall || !B.NumInstructions) continue;
            for (uint64_t At = 0; At < B.Size; At += 248) {
              const uint8_t Length = std::min<uint64_t>(B.Size - At, 248);
              auto CRC = OD->Constant(FEXCore::Utils::crc32(reinterpret_cast<uint8_t*>(B.Entry + At), Length));
              auto Differs = OD->_ValidateCode(CRC, OD->_EntrypointOffset(GPRSize, B.Entry + At - GuestRIP), Length);
              Changed = Changed ? OD->_Or(IR::OpSize::i64Bit, Changed, Differs) : Differs;
            }
          }
          // Where it has changed, another number, so that no other thread takes it for compared.
          OD->_StoreMemGPR(IR::OpSize::i32Bit, OD->Constant(reinterpret_cast<uint64_t>(CodeCheck)),
                           OD->_Sub(IR::OpSize::i32Bit, Now, Changed), IR::OpSize::i32Bit);
          auto ChangedCond = OD->CondJump(Changed);
          auto ChangedBlock = OD->CreateNewCodeBlockAtEnd();
          OD->SetTrueJumpTarget(ChangedCond, ChangedBlock);
          OD->SetFalseJumpTarget(ChangedCond, BodyBlock);

          OD->SetCurrentCodeBlock(ChangedBlock);
          OD->StartNewBlock();
          OD->_ThreadRemoveCodeEntry(OD->_EntrypointOffset(GPRSize, 0), OD->_EntrypointOffset(GPRSize, 0));

          OD->SetCurrentCodeBlock(BodyBlock);
          OD->StartNewBlock();
        }

        if ((!CodeCheck || Block.MonoTailcall) &&
            (Config.SMCChecks == FEXCore::Config::CONFIG_SMC_FULL || Block.ForceFullSMCDetection) &&
"""))
    # Test 36: the runtime does not tell the name of Mono's file, so that none of FEX's care for Mono was on.
    # Its code is known by its size and its bytes instead, when the first of it is translated.
    edit("Source/Windows/Common/InvalidationTracker.h", (
"  bool MonoBackpatcherDetectionPending {false};\n", """  void LookForMono(uint64_t Start, uint64_t End);
  std::atomic<bool> MonoFound {false};
  std::atomic<uint32_t> LargeCodeTold {0};
  std::atomic<uint64_t> LargeCodeLast {0};
  bool MonoBackpatcherDetectionPending {false};
"""))
    edit("Source/Windows/Common/InvalidationTracker.cpp", (
"""  if (MonoHacks && (Name == "mono-2.0-bdwgc.dll" || Name == "mono.dll")) {
""", """#ifdef FEX_HORIZON
  if (false) {  // see LookForMono
#else
  if (MonoHacks && (Name == "mono-2.0-bdwgc.dll" || Name == "mono.dll")) {
#endif
"""), (
"FEXCore::HLE::ExecutableRangeInfo InvalidationTracker::QueryExecutableRange(uint64_t Address) {\n",
"""#ifdef FEX_HORIZON
// The code of YARG 0.15.0's mono-2.0-bdwgc.dll. Called with IntervalsLock held: neither locks nor takes memory.
void InvalidationTracker::LookForMono(uint64_t Start, uint64_t End) {
  static constexpr uint8_t Reserve[] = {0x48, 0x89, 0x5c, 0x24, 0x08, 0x48, 0x89, 0x6c, 0x24, 0x10, 0x48, 0x89,
                                        0x74, 0x24, 0x18, 0x57, 0x48, 0x83, 0xec, 0x20, 0xf6, 0x41, 0x18, 0x02};
  static constexpr uint8_t Patched[] = {0x87, 0x7b, 0xfc, 0xeb, 0x17, 0x80, 0x7c, 0x24, 0x27, 0x41, 0x75, 0x10,
                                        0x80, 0xf9, 0xff, 0x75, 0x0b, 0x3c, 0x15, 0x75, 0x07, 0x8b, 0x43, 0xfc,
                                        0x48, 0x87, 0x3c, 0x18, 0x48, 0x8b, 0x4c, 0x24, 0x30, 0x48, 0x33, 0xcc,
                                        0xe8, 0xf5, 0x12, 0x02, 0x00, 0x48, 0x83, 0xc4, 0x58, 0x5f, 0x5b, 0xc3};
  static constexpr uint64_t ReserveAt = 0x6d8d0, PatchedAt = 0x4ca312, CountAt = 0x4ca32e;

  // The interval starts with the file's .text, or with the file where all of it can be run.
  for (const uint64_t Before : {0x1000ULL, 0ULL}) {
    const uint64_t Address = Start - Before;
    if (End < Start || Start < Before || End - Address < PatchedAt + sizeof(Patched)) continue;
    if (memcmp(reinterpret_cast<void*>(Address + ReserveAt), Reserve, sizeof(Reserve)) ||
        memcmp(reinterpret_cast<void*>(Address + PatchedAt), Patched, sizeof(Patched))) continue;
    if (MonoFound.exchange(true)) return;
    FEX_CONFIG_OPT(MonoHacks, MONOHACKS);
    FEX_CONFIG_OPT(MaxInst, MAXINST);
    FEX_CONFIG_OPT(Multiblock, MULTIBLOCK);
    const bool Usable = MonoHacks && Multiblock && MaxInst() >= 500;
    FEXCore::Allocator::HorizonMark("Mono found, its code is compared only after it makes some", Usable);
    if (!Usable) return;
    CTX.MarkMonoCodeWriters(Address + ReserveAt, Address + CountAt);
    MonoBase = Address;
    MonoEnd = End;
    MonoBackpatcherDetectionPending = true;
    CTX.MarkMonoDetected();
    return;
  }
  if (End - Start > PatchedAt && LargeCodeLast.exchange(Start) != Start && LargeCodeTold.fetch_add(1) < 12) {
    FEXCore::Allocator::HorizonMark("large code, not Mono's, at", Start);
    FEXCore::Allocator::HorizonMark("  to", End);
  }
}
#endif

FEXCore::HLE::ExecutableRangeInfo InvalidationTracker::QueryExecutableRange(uint64_t Address) {
"""), (
"""    return {};
  }
  const auto RWXResult = RWXIntervals.Query(Address);
""", """    return {};
  }
  const auto RWXResult = RWXIntervals.Query(Address);
#ifdef FEX_HORIZON
  if (!RWXResult.Enclosed && !MonoFound.load(std::memory_order_relaxed)) LookForMono(XResult.Interval.Offset, XResult.Interval.End);
#endif
"""))
# FEX_TRACE=1, to find a crash.
if os.environ.get("FEX_TRACE"):
# Test 30: every thread notes each block that it enters, with the program's registers, and each
# piece of a block, in memory that a helper reads after a crash (struct trace_thread in last_trace.h).
    edit("FEXCore/include/FEXCore/Core/CoreState.h", (
"""  uint32_t SuspendDoorbell {};
""", """  uint32_t SuspendDoorbell {};
  uint64_t HorizonTrace {};
"""))
    edit("FEXCore/include/FEXCore/Utils/Horizon.h", (
"bool HorizonAttachThread();\n", "bool HorizonAttachThread(uint64_t* Trace = nullptr);\n"))
    edit("Source/Windows/Common/Horizon.cpp", (
"""bool HorizonAttachThread() {
  return Call(WINE_NX_FEX_ATTACH_THREAD, nullptr) == 0;
""", """bool HorizonAttachThread(uint64_t* Trace) {
  return Call(WINE_NX_FEX_ATTACH_THREAD, Trace) == 0;
"""))
    edit("Source/Windows/ARM64EC/Module.cpp", (
"""  if (!FEXCore::Allocator::HorizonAttachThread()) return STATUS_NO_MEMORY;
""", """  static uint64_t NoTrace[512]; // for a runtime that has no place for it
  uint64_t Trace {};
  if (!FEXCore::Allocator::HorizonAttachThread(&Trace)) return STATUS_NO_MEMORY;
"""), (
"""  auto* Thread = CTX->CreateThread();
""", """  auto* Thread = CTX->CreateThread();
#ifdef FEX_HORIZON
  Thread->CurrentFrame->HorizonTrace = Trace ? Trace : reinterpret_cast<uint64_t>(NoTrace);
#endif
"""))
    edit("FEXCore/Source/Interface/Core/JIT/JIT.cpp", (
"""  str(TMP1, STATE, offsetof(FEXCore::Core::CPUState, InlineJITBlockHeader));
""", """  str(TMP1, STATE, offsetof(FEXCore::Core::CPUState, InlineJITBlockHeader));
#ifdef FEX_HORIZON
  // The temporaries hold nothing here, and none of this changes the flags.
  ldr(TMP2, STATE_PTR(CpuStateFrame, HorizonTrace));
  ldr(TMP3.W(), TMP2, 0);
  stp<ARMEmitter::IndexType::OFFSET>(ARMEmitter::XReg::x8, ARMEmitter::XReg::x0, TMP2, 16);
  stp<ARMEmitter::IndexType::OFFSET>(ARMEmitter::XReg::x1, ARMEmitter::XReg::x27, TMP2, 32);
  stp<ARMEmitter::IndexType::OFFSET>(ARMEmitter::XReg::x23, ARMEmitter::XReg::x29, TMP2, 48);
  stp<ARMEmitter::IndexType::OFFSET>(ARMEmitter::XReg::x25, ARMEmitter::XReg::x26, TMP2, 64);
  stp<ARMEmitter::IndexType::OFFSET>(ARMEmitter::XReg::x2, ARMEmitter::XReg::x3, TMP2, 80);
  stp<ARMEmitter::IndexType::OFFSET>(ARMEmitter::XReg::x4, ARMEmitter::XReg::x5, TMP2, 96);
  stp<ARMEmitter::IndexType::OFFSET>(ARMEmitter::XReg::x19, ARMEmitter::XReg::x20, TMP2, 112);
  stp<ARMEmitter::IndexType::OFFSET>(ARMEmitter::XReg::x21, ARMEmitter::XReg::x22, TMP2, 128);
  ubfx(ARMEmitter::Size::i64Bit, TMP4, TMP3, 0, 7);
  add(ARMEmitter::Size::i64Bit, TMP4, TMP2, TMP4, ARMEmitter::ShiftType::LSL, 3);
  str(TMP1, TMP4, 256);
  add(ARMEmitter::Size::i32Bit, TMP3, TMP3, 1);
  str(TMP3.W(), TMP2, 0);
#endif
"""), (
"""      BindOrRestart(Target);
    }

    for (auto""", """      BindOrRestart(Target);
#ifdef FEX_HORIZON
      adr(TMP1, 0u);
      ldr(TMP2, STATE_PTR(CpuStateFrame, HorizonTrace));
      str(TMP1, TMP2, 8);
#endif
    }

    for (auto"""))
# One buffer that was unused for five seconds was unmapped each time a thread took another.
# The crash comes as threads work again after such a rest: keep them for the next taker.
edit("FEXCore/include/FEXCore/Utils/ThreadPoolAllocator.h", (
"""        if (LastUsed != BuffersEnd) {
""", """#ifdef FEX_HORIZON
        LastUsed = BuffersEnd;
#endif
        if (LastUsed != BuffersEnd) {
"""))
print(f"{count} edits")
