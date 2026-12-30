// Emits every kind of forward reference with separate writable and executable memory, as on
// Switch 2, and compares with plain memory. The executable side stays zero until published.
#include <CodeEmitter/Emitter.h>
#include <cstdio>
#include <cstdlib>
#include <cstring>
alignas(4096) static uint8_t Exec[4096], Write[4096], Plain[4096];
static bool Split;
namespace FEXCore::Allocator {
void* HorizonWritableAddress(const void* P) {
  auto A = static_cast<const uint8_t*>(P);
  return Split && A >= Exec && A < Exec + sizeof(Exec) ? Write + (A - Exec) : const_cast<uint8_t*>(A);
}
void HorizonFlushICache(void*, size_t) {}
void* aligned_alloc(size_t A, size_t N) { return std::aligned_alloc(A, (N + A - 1) / A * A); }
void aligned_free(void* P) { std::free(P); }
}
using namespace ARMEmitter;
static size_t Emit(uint8_t* Base) {
  Emitter E(Base, 4096);
  ForwardLabel L[7];
  E.tbz(XReg::x1, 0, &L[0]);
  (void)E.cbnz(Size::i64Bit, Reg::r2, &L[1]);
  (void)E.b(&L[2]);
  (void)E.b(Condition::CC_EQ, &L[3]);
  E.ldr(XReg::x4, &L[4]);
  (void)E.adr(Reg::r5, &L[5]);
  E.LongAddressGen(Reg::r6, &L[6]);
  E.nop();
  for (auto& Label : L) { if (!E.Bind(&Label)) std::puts("not bound"); E.nop(); }
  return E.GetCursorOffset();
}
int main() {
  size_t Size = Emit(Plain);
  Split = true;
  bool Same = Emit(Exec) == Size;
  const auto *P = reinterpret_cast<uint32_t*>(Plain), *W = reinterpret_cast<uint32_t*>(Write);
  int Bad = 0;
  for (size_t i = 0; i < Size / 4; i++)
    if (P[i] != W[i]) { std::printf("instruction %zu: %08x, expected %08x\n", i, W[i], P[i]); Bad++; }
  std::printf("%s: %zu instructions, %d wrong\n", Same && !Bad ? "ok" : "FAILED", Size / 4, Bad);
  return !Same || Bad;
}
