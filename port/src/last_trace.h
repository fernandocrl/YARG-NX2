/* What every thread did last, kept in the program's own data, where kaiHEN's RO can read it for
 * another process. The helper (port/trace-helper) saves it once the program has died: the console
 * neither tells a program where it crashed nor leaves it a moment to write anything.
 * Shared by the runtime, the helper and, for the layout of a thread, FEX's JIT. */
#pragma once
#include <stdint.h>

#define TRACE_MAGIC    0x3445434152545159ull  /* "YQTRACE4" */
#define TRACE_THREADS  160
#define TRACE_BLOCKS   128
#define TRACE_CALLS    88
#define TRACE_CODES    1024
#define TRACE_PASSES   16
#define TRACE_TARGETS  8
#define TRACE_REQUEST  "/switch/yarg-nx2/logs/trace-request.bin"
#define TRACE_INSIDE   0xffffffffu

struct trace_call
{
    uint64_t tick;
    uint32_t kind;   /* 1 << 28 | system call, or 2 << 28 | number of the native function */
    uint32_t ticks;  /* it took; TRACE_INSIDE while it runs */
    uint64_t target, arg;
};
struct trace_thread
{
    uint32_t blocks, tid;           /* FEX's JIT writes blocks, place, regs and block */
    uint64_t place;                 /* in translated code: the last piece of a block to begin */
    uint64_t regs[16];              /* rax rcx rdx rbx rsp rbp rsi rdi r8-r15 as the last block began */
    uint32_t calls, pad;
    uint64_t teb, spare[12];
    uint64_t block[TRACE_BLOCKS];   /* the start of each block's translated code, round and round */
    struct trace_call call[TRACE_CALLS];
};
struct trace_code { uint64_t host, rip; uint32_t size, guest; uint8_t bytes[232]; };
/* What the driver was about to read as a render pass began (src/vk_keep.c). */
struct trace_target
{
    uint64_t view, image;
    uint32_t view_state, image_state, newer, pad;
    uint8_t view_bytes[480], image_bytes[4096];
};
struct trace_pass
{
    uint32_t inside, ready, tid, count, pass_state, framebuffer_state;
    uint64_t commands, begin[8];    /* VkRenderPassBeginInfo */
    uint8_t spare[160], framebuffer_bytes[256], pass_bytes[1024], command_bytes[2560];
    struct trace_target target[TRACE_TARGETS];
};
struct trace
{
    uint64_t magic;
    uint32_t size, threads, codes, presents;
    uint32_t done;                  /* the program ends in good order */
    uint32_t helper;                /* the helper writes 1 here when it can read this */
    uint64_t place;                 /* of this structure */
    uint32_t passes;
    uint8_t spare[4096 - 44];
    struct trace_code code[TRACE_CODES];
    struct trace_thread thread[TRACE_THREADS];
    struct trace_pass pass[TRACE_PASSES];
};
struct trace_request { uint64_t magic, address, size; char output[104]; };

_Static_assert( sizeof(struct trace_thread) == 4096, "a thread" );
_Static_assert( __builtin_offsetof( struct trace_thread, block ) == 256, "its blocks" );
_Static_assert( sizeof(struct trace_code) == 256, "a piece of code" );
_Static_assert( sizeof(struct trace_target) == 4608 && sizeof(struct trace_pass) == 4096 + 8 * 4608, "a render pass" );
_Static_assert( __builtin_offsetof( struct trace, code ) == 4096, "the head" );
