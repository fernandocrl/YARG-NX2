#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
"""Applies the Switch 2 port to an Autorun checkout.

    python3 -I apply.py <autorun checkout>

Made for Autorun 19945cb65bf28a13173b7db3564eafbe00f47c9d. Each edit names the
text that it replaces, which has to be there exactly once: another version of
Autorun stops the script before it writes anything. The edits are under
__SWITCH2__ or YARG_NX2; the name of the card's folder (RENAMED) changes for both.

    python3 -I apply.py --files     lists the files of Autorun that it changes
"""
import os
import pathlib
import re
import shutil
import sys

HERE = pathlib.Path(__file__).resolve().parent
EDITS = []


def edit(path, old, new):
    EDITS.append((path, old, new))


HORIZON = "dlls/ntdll/unix/horizon.c"

# ---- memory: code mappings through kaiHEN's RO ----------------------------

edit(HORIZON, """/* Wine-visible memory uses AliasCode mappings so RW pages can later become RX. */
static int check_code_memory_syscalls(void)
{
""", """#ifdef __SWITCH2__
#include "horizon_ro.h"
#endif

/* Wine-visible memory uses AliasCode mappings so RW pages can later become RX. */
static int check_code_memory_syscalls(void)
{
#ifdef __SWITCH2__
    if (horizon_ro_available()) return 0;
    errno = ENOSYS;
    return -1;
#endif
""")

edit(HORIZON, """    rc = svcSetProcessMemoryPermission( envGetOwnProcessHandle(), (u64)addr, size,
                                        get_horizon_perm( effective_prot ) );
    if (R_FAILED(rc))
    {
        char at[96], from[96];
""", """#ifdef __SWITCH2__
    rc = horizon_ro_protect( addr, size, get_horizon_perm( effective_prot ) );
#else
    rc = svcSetProcessMemoryPermission( envGetOwnProcessHandle(), (u64)addr, size,
                                        get_horizon_perm( effective_prot ) );
#endif
    if (R_FAILED(rc))
    {
        char at[96], from[96];
""")

edit(HORIZON, """    if (effective_prot & PROT_EXEC) armDCacheFlush( source, size );

    rc = svcMapProcessCodeMemory( envGetOwnProcessHandle(), (u64)addr, (u64)source, size );
""", """#ifdef __SWITCH2__
    /* With its permission at once: a second request to RO for it would map
     * the range again. */
    rc = horizon_ro_map( addr, source, size, get_horizon_perm( effective_prot ) );
#else
    if (effective_prot & PROT_EXEC) armDCacheFlush( source, size );

    rc = svcMapProcessCodeMemory( envGetOwnProcessHandle(), (u64)addr, (u64)source, size );
#endif
""")

edit(HORIZON, """    note_alias_source( source, addr, size, TRUE );

    if (set_code_memory_perm( addr, source, size, prot, FALSE ))
    {
""", """    note_alias_source( source, addr, size, TRUE );
#ifdef __SWITCH2__
    return 0;
#endif

    if (set_code_memory_perm( addr, source, size, prot, FALSE ))
    {
""")

edit(HORIZON, """    if (check_code_memory_syscalls()) return -1;

    rc = svcUnmapProcessCodeMemory( envGetOwnProcessHandle(), (u64)addr, (u64)source, size );
    if (R_FAILED(rc))
    {
        char at[96], from[96];

        if (releasing_everything) return -1;
""", """    if (check_code_memory_syscalls()) return -1;

#ifdef __SWITCH2__
    rc = horizon_ro_unmap( addr, source, size );
#else
    rc = svcUnmapProcessCodeMemory( envGetOwnProcessHandle(), (u64)addr, (u64)source, size );
#endif
    if (R_FAILED(rc))
    {
        char at[96], from[96];

        if (releasing_everything) return -1;
""")

# Every permission change goes through the record, which knows what the page is.
edit(HORIZON, """        mapping->prot = new_prot;
        return 0;
    }

    if (!(old_prot & (PROT_WRITE | PROT_EXEC)) && !(new_prot & PROT_EXEC) &&
""", """        mapping->prot = new_prot;
        return 0;
    }
#ifdef __SWITCH2__
    if (set_code_memory_perm( mapping->addr, source, mapping->size, prot, FALSE )) return -1;
    mapping->prot = new_prot;
    return 0;
#endif

    if (!(old_prot & (PROT_WRITE | PROT_EXEC)) && !(new_prot & PROT_EXEC) &&
""")

# FEX's write tracking of pages that hold translated x86 code.
edit(HORIZON, """        rc = svcSetMemoryPermission( base, 0x1000, get_horizon_perm( prot ) );
        if (R_FAILED(rc) && !enable && (mapping->prot & PROT_EXEC))
""", """#ifdef __SWITCH2__
        rc = horizon_ro_protect( base, 0x1000, get_horizon_perm( prot ) );
        if (0)
#else
        rc = svcSetMemoryPermission( base, 0x1000, get_horizon_perm( prot ) );
        if (R_FAILED(rc) && !enable && (mapping->prot & PROT_EXEC))
#endif
""")

# Box64's arenas. This port runs programs with FEX; Box64 is told there is no
# code memory, as the system call that asks for it would end the process.
edit(HORIZON, """    memset( out, 0, sizeof(*out) );
    *rc = 0;
    if (R_FAILED( (res = svcCreateCodeMemory( &handle, source, size )) ))
""", """    memset( out, 0, sizeof(*out) );
    *rc = 0;
    if (!envIsSyscallHinted( 0x4b ) || !envIsSyscallHinted( 0x4c ))
    {
        *rc = MAKERESULT( Module_Libnx, LibnxError_JitUnavailable );
        return 0;
    }
    if (R_FAILED( (res = svcCreateCodeMemory( &handle, source, size )) ))
""")

# ---- the FEX JIT's code memory ---------------------------------------------

JIT = "horizon-wine/source/fex_jit.c"

edit(JIT, """#ifdef __SWITCH__
#include <switch.h>
#else
#include <sys/mman.h>
""", """#ifdef __SWITCH__
#include <switch.h>
#ifdef __SWITCH2__
/* kaihen.h uses C11's static_assert; Autorun is built as gnu99. */
#ifndef static_assert
#define static_assert _Static_assert
#endif
#include <kaihen.h>
#endif
#else
#include <sys/mman.h>
""")
edit(JIT, """    Handle handle;
    unsigned int owner_mapped, slave_mapped;
#endif
} *arenas;
""", """    Handle handle;
    unsigned int owner_mapped, slave_mapped;
#ifdef __SWITCH2__
    Jit jit;
    unsigned int jit_open;
#endif
#endif
} *arenas;
""")
edit(JIT, """    *stage = "syscalls";
    if (!envIsSyscallHinted(0x4b)""", """#ifdef __SWITCH2__
    /* kaiHEN's RO maps the code. rw is not a second view of rx but a buffer:
     * wine_nx_fex_jit_flush has RO copy what was written there, and FEX
     * flushes each write that it makes. */
    (void)alignment; (void)rw; (void)rx; (void)handle;
    *stage = "jit-create";
    arena->handle = INVALID_HANDLE;
    arena->size = size;
    if (R_FAILED(rc = jitCreate( &arena->jit, size )))
    {
        arena->size = 0;
        return rc;
    }
    arena->jit_open = 1;
    arena->rx = jitGetRxAddr( &arena->jit );
    arena->rw = jitGetRwAddr( &arena->jit );
    if (arena->rw != arena->jit.src_addr) return 0;
    /* An old kaiHEN without RO's view of the code cannot change single blocks. */
    *stage = "jit-alias";
    rc = MAKERESULT( Module_Libnx, LibnxError_JitUnavailable );
    close_arena( arena );
    return rc;
#endif
    *stage = "syscalls";
    if (!envIsSyscallHinted(0x4b)""")
edit(JIT, """    arena->ready = 0;
#ifdef __SWITCH__
    if (arena->slave_mapped)""", """    arena->ready = 0;
#ifdef __SWITCH2__
    if (arena->jit_open && R_FAILED(jitClose( &arena->jit ))) return EIO;
    memset( arena, 0, sizeof(*arena) );
    return 0;
#endif
#ifdef __SWITCH__
    if (arena->slave_mapped)""")
edit(JIT, """        char *rw = (char *)mapping->rw + offset;
#ifdef __SWITCH__
        armDCacheFlush( rw, size );
        armICacheInvalidate( (void *)rx, size );
#else""", """        char *rw = (char *)mapping->rw + offset;
#ifdef __SWITCH2__
        KaihenJitRange range = { 0 };

        (void)rw;
        range.offset = (uintptr_t)rx - (uintptr_t)mapping->arena->rx;
        range.size = size;
        (void)offset;
        if (R_FAILED(kaihenJitPublishRanges( &mapping->arena->jit, &range, 1 )))
        {
            pthread_mutex_unlock( &mapping_lock );
            return EIO;
        }
#elif defined(__SWITCH__)
        armDCacheFlush( rw, size );
        armICacheInvalidate( (void *)rx, size );
#else""")

# ---- Vulkan ----------------------------------------------------------------

VULKAN = "dlls/win32u/winnx_vulkan.c"

edit(VULKAN, """extern VkResult nvk_switch_allocate_shared_memory(
""", """#ifdef __SWITCH2__
/* OunceVK does not have mesa-switch's functions to share a memory object
 * between devices. Direct3D's shared textures use them; Vulkan games do not. */
static VkResult nvk_switch_allocate_shared_memory( VkDevice device, const VkMemoryAllocateInfo *info,
                                                   const VkAllocationCallbacks *allocator, uint32_t nvmap_id,
                                                   VkDeviceMemory *memory_out )
{
    return VK_ERROR_FEATURE_NOT_PRESENT;
}
static bool nvk_switch_export_memory( VkDeviceMemory memory, uint32_t *nvmap_id, void **reference )
{
    return false;
}
static void nvk_switch_release_memory_reference( void *reference ) {}
#else
extern VkResult nvk_switch_allocate_shared_memory(
""")
edit(VULKAN, """extern void nvk_switch_release_memory_reference( void *reference );
""", """extern void nvk_switch_release_memory_reference( void *reference );
#endif
""")

# ---- start YARG ------------------------------------------------------------

RUNTIME = "horizon-wine/source/runtime.c"

edit(RUNTIME, """    log_main_thread = pthread_self();
    log_main_thread_set = 1;
    if (argc > 0""", """#ifdef YARG_NX2
    /* This program is for one game. Without the game's files the launcher
     * opens, which says what the card has. */
    static char *yarg_argv[] = { NULL, (char *)WINE_DRIVE_C "/YARG/YARG.exe", NULL };

    if (argc < 2 && !access( yarg_argv[1], F_OK ))
    {
        yarg_argv[0] = argc > 0 && argv[0] ? argv[0] : (char *)WINE_NX_RUNTIME_NRO;
        argc = 2;
        argv = yarg_argv;
    }
#endif
    log_main_thread = pthread_self();
    log_main_thread_set = 1;
    if (argc > 0""")


# ---- exceptions: do not depend on them where that can be avoided ----------

# Autorun enters Windows code by raising BRK and changing the context that the
# kernel returns to. Without a loader that passes exceptions on, BRK ends the
# process. Where nothing was interrupted, a branch through x17 does the same.
edit(HORIZON, """    if (horizon_uses_fex())
    {
        CONTEXT resume = *context;
""", """#ifndef __SWITCH2__
    if (horizon_uses_fex())
#else
    if (0)
#endif
    {
        CONTEXT resume = *context;
""")

edit(HORIZON, """void __libnx_exception_handler( ThreadExceptionDump *ctx )
{
    EXCEPTION_RECORD rec = { 0 };
    DWORD64 esr = ctx->esr;
    NTSTATUS status;
    char buf[512];
""", """#ifdef YARG_NX2
/* Whether the console gives this program its own exceptions (runtime.c). */
int yarg_nx2_exceptions = 1;
static volatile int yarg_nx2_testing;
static jmp_buf yarg_nx2_test_return;

/* Raises an exception, a bad read or a BRK, and returns once handled. */
void yarg_nx2_raise( int brk )
{
    if (setjmp( yarg_nx2_test_return )) return;
    yarg_nx2_testing = 1;
    if (brk) __asm__ volatile( "brk #1" );
    else __asm__ volatile( "ldr wzr, [%0]" : : "r"((ULONG_PTR)16) : "memory" );
}
#endif

void __libnx_exception_handler( ThreadExceptionDump *ctx )
{
    EXCEPTION_RECORD rec = { 0 };
    DWORD64 esr = ctx->esr;
    NTSTATUS status;
    char buf[512];

#ifdef YARG_NX2
    if (yarg_nx2_testing)
    {
        yarg_nx2_testing = 0;
        longjmp( yarg_nx2_test_return, 1 );
    }
#endif
""")

# Memory given on the first access needs that access to raise an exception.
edit(HORIZON, """#define HORIZON_LAZY_MAPPING_MIN   ((size_t)256 * 1024 * 1024)
""", """#ifdef YARG_NX2
extern int yarg_nx2_exceptions;
#define HORIZON_LAZY_MAPPING_MIN   (yarg_nx2_exceptions ? (size_t)256 * 1024 * 1024 : ~(size_t)0)
#else
#define HORIZON_LAZY_MAPPING_MIN   ((size_t)256 * 1024 * 1024)
#endif
""")

# A crash leaves no time to write a buffer: each line goes to the card at once.
edit(RUNTIME, """static int log_line_is_urgent( const char *line )
{
""", """static int log_line_is_urgent( const char *line )
{
#ifdef YARG_NX2
    if (strncmp( line, "[SYSCALL]", 9 )) return 1;
#endif
""")

edit(RUNTIME, """    low_window_available = wine_nx_low_window_probe( log_line_plain );
""", """    low_window_available = wine_nx_low_window_probe( log_line_plain );
#ifdef YARG_NX2
    yarg_nx2_test_exceptions();
    if (yarg_nx2_shared_page_taken())
    {
        yarg_nx2_ask_for_restart();
        consoleExit( NULL );
        leave_cleanly();
        return 0;
    }
#endif
""")

edit(RUNTIME, """static void stall_watch( void *arg )
{
""", """#ifdef YARG_NX2
#define YARG_NX2_VERSION "0.1"
#define YARG_NX2_BUILD "37"
#define YARG_NX2_STATE RUNTIME_LOGS "/exceptions.txt"

static int read_first_line( const char *path, char *line, size_t size );

static void yarg_nx2_save_state( const char *state )
{
    FILE *file = fopen( YARG_NX2_STATE, "w" );
    if (!file) return;
    fputs( state, file );
    fclose( file );
}

/* Finds out whether this console's loader gives a program its exceptions. If
 * it does not, the test ends the process. So what is being tested is on the
 * card first, and the next start reads the answer there. */
static void yarg_nx2_test_exceptions(void)
{
    extern int yarg_nx2_exceptions;
    extern void yarg_nx2_raise( int brk );
    char state[32] = "";

    log_line( "[YARG] YARG-NX2 " YARG_NX2_VERSION ", build " YARG_NX2_BUILD );
    read_first_line( YARG_NX2_STATE, state, sizeof(state) );
    if (!strcmp( state, "testing read" )) yarg_nx2_save_state( strcpy( state, "none" ) );
    else if (!strcmp( state, "testing brk" )) yarg_nx2_save_state( strcpy( state, "read only" ) );
    else if (strcmp( state, "none" ) && strcmp( state, "read only" ) && strcmp( state, "all" ))
    {
        log_line( "[YARG] testing exceptions; if the program closes here, start it again" );
        yarg_nx2_save_state( "testing read" );
        yarg_nx2_raise( 0 );
        log_line( "[YARG] a bad read reached the handler" );
        yarg_nx2_save_state( "testing brk" );
        yarg_nx2_raise( 1 );
        log_line( "[YARG] a BRK reached the handler" );
        yarg_nx2_save_state( strcpy( state, "all" ) );
    }
    yarg_nx2_exceptions = strcmp( state, "none" ) != 0;
    log_line( "[YARG] exceptions delivered to this program: %s", state );
}
#endif

static void stall_watch( void *arg )
{
""")

# ---- a console that gives a program no exceptions -------------------------

# What stands in for a fault that is caught: the kernel is asked beforehand.
edit(HORIZON, """/* Raises an exception, a bad read or a BRK, and returns once handled. */
""", """/* Whether every page of a buffer may be read, or written, in place of trying. */
int yarg_nx2_accessible( const void *ptr, size_t size, int write )
{
    u64 pos = (ULONG_PTR)ptr, end = pos + size;
    u32 needed = write ? Perm_Rw : Perm_R, page;
    MemoryInfo info;

    if (end < pos) return 0;
    while (pos < end)
    {
        if (R_FAILED( svcQueryMemory( &info, &page, pos ) ) || (info.perm & needed) != needed) return 0;
        pos = info.addr + info.size;
        if (!pos) break;
    }
    return 1;
}

/* Raises an exception, a bad read or a BRK, and returns once handled. */
""")

# FEX's doorbell is a BRK, which ends the process there: say so first.
edit(HORIZON, """    if (!teb || !(area = teb->ChpeV2CpuAreaInfo) || !area->SuspendDoorbell) return;
""", """    if (!teb || !(area = teb->ChpeV2CpuAreaInfo) || !area->SuspendDoorbell) return;
#ifdef YARG_NX2
    {
        extern int yarg_nx2_exceptions;
        static int told;

        if (value && !yarg_nx2_exceptions && !told++)
            wine_nx_runtime_trace( "[YARG] the program pauses a thread; the FEX module of this test build is needed for that" );
    }
#endif
""")

VIRTUAL = "dlls/ntdll/unix/virtual.c"

edit(VIRTUAL, """static inline BYTE get_horizon_page_vprot( BYTE vprot )
{
""", """extern int yarg_nx2_exceptions __attribute__((weak));
extern int yarg_nx2_accessible( const void *ptr, size_t size, int write ) __attribute__((weak));

static inline BOOL yarg_nx2_no_faults(void)
{
    return &yarg_nx2_exceptions && !yarg_nx2_exceptions;
}

static inline BYTE get_horizon_page_vprot( BYTE vprot )
{
    if (yarg_nx2_no_faults()) return vprot;
""")
# A thread's stack is there from the start instead of growing by faults.
edit(VIRTUAL, """        initial_commit = min( initial_commit, size - 2 * host_page_size );
""", """        initial_commit = min( initial_commit, size - 2 * host_page_size );
        if (yarg_nx2_no_faults()) initial_commit = size - 2 * host_page_size;
""")
# FEX checks the code on a page when it runs it if the page cannot be protected.
edit(VIRTUAL, """    if (!base || ((ULONG_PTR)base & host_page_mask)) return STATUS_INVALID_PARAMETER;
    server_enter_uninterrupted_section( &virtual_mutex, &sigset );
    view = find_view( base, host_page_size );
""", """    if (!base || ((ULONG_PTR)base & host_page_mask)) return STATUS_INVALID_PARAMETER;
    if (enable && yarg_nx2_no_faults()) return STATUS_NOT_SUPPORTED;
    server_enter_uninterrupted_section( &virtual_mutex, &sigset );
    view = find_view( base, host_page_size );
""")
edit(VIRTUAL, """    struct file_view *view;
    sigset_t sigset;

    server_enter_uninterrupted_section( &virtual_mutex, &sigset );
    if (!enable_write_exceptions && enable)  /* change all existing views */
""", """    struct file_view *view;
    sigset_t sigset;

#ifdef __SWITCH__
    if (yarg_nx2_no_faults()) return;
#endif
    server_enter_uninterrupted_section( &virtual_mutex, &sigset );
    if (!enable_write_exceptions && enable)  /* change all existing views */
""")
# Write watches are faults; a garbage collector that is refused them does without.
edit(VIRTUAL, """    if ((type & MEM_RESERVE) || !base)
    {
        if (!(status = get_vprot_flags( protect, &vprot, FALSE )))
        {
""", """    if ((type & MEM_RESERVE) || !base)
    {
#ifdef __SWITCH__
        if ((type & MEM_WRITE_WATCH) && yarg_nx2_no_faults()) status = STATUS_NOT_SUPPORTED;
        else
#endif
        if (!(status = get_vprot_flags( protect, &vprot, FALSE )))
        {
""")
for kind, write in (("read", 0), ("write", 1)):
    signature = {"read": "BOOL virtual_check_buffer_for_read( const void *ptr, SIZE_T size )",
                 "write": "BOOL virtual_check_buffer_for_write( void *ptr, SIZE_T size )"}[kind]
    edit(VIRTUAL, signature + """
{
    if (!size) return TRUE;
    if (!ptr) return FALSE;
""", signature + """
{
    if (!size) return TRUE;
    if (!ptr) return FALSE;
#ifdef __SWITCH__
    if (yarg_nx2_no_faults()) return yarg_nx2_accessible( ptr, size, %d );
#endif
""" % write)
edit(VIRTUAL, """static NTSTATUS read_own_memory( const void *addr, void *buffer, SIZE_T size )
{
    NTSTATUS status;

""", """static NTSTATUS read_own_memory( const void *addr, void *buffer, SIZE_T size )
{
    NTSTATUS status;

#ifdef __SWITCH__
    if (yarg_nx2_no_faults() && size &&
        (!yarg_nx2_accessible( addr, size, 0 ) || !yarg_nx2_accessible( buffer, size, 1 )))
        return STATUS_PARTIAL_COPY;
#endif
""")

edit(RUNTIME, """            wine_nx_lazy_file_views = 1;
    }
""", """            wine_nx_lazy_file_views = 1;
    }
#ifdef YARG_NX2
    {
        extern int yarg_nx2_exceptions;

        if (!yarg_nx2_exceptions) wine_nx_lazy_file_views = 0;
    }
#endif
""")
# fflush leaves a line with the system, which loses it when the process ends.
edit(RUNTIME, """        if (!log_flusher_running || log_line_is_urgent( line )) fflush( log_file );
""", """        if (!log_flusher_running || log_line_is_urgent( line )) fflush( log_file );
#ifdef YARG_NX2
        /* System calls are too many to wait for the card at each; the flusher sees to them. */
        if (strncmp( line, "[SYSCALL]", 9 )) fsync( fileno( log_file ) );
        else log_unsaved = 1;
#endif
""")
edit(RUNTIME, """static int log_flusher_quit;
""", """static int log_flusher_quit;
#ifdef YARG_NX2
static int log_unsaved; /* under log_mutex */
#endif
""")
edit(RUNTIME, """        pthread_mutex_lock( &log_mutex );
        fflush( log_file );
        pthread_mutex_unlock( &log_mutex );
        /* Writes held back""", """        pthread_mutex_lock( &log_mutex );
        fflush( log_file );
#ifdef YARG_NX2
        if (log_unsaved) fsync( fileno( log_file ) );
        log_unsaved = 0;
#endif
        pthread_mutex_unlock( &log_mutex );
        /* Writes held back""")
# Whether the program is getting on, every ten seconds, and where it stands once a minute.
edit(RUNTIME, """        if (quiet >= 2 && reported < 3)
        {
""", """#ifdef YARG_NX2
        {
            extern unsigned int wine_nx_syscalls __attribute__((weak));
            static unsigned int ticks;

            extern void wine_nx_open_files( int *now, int *highest );
            int open_files, most_files;

            if (!(++ticks & 1))
            {
                wine_nx_open_files( &open_files, &most_files );
                log_line( "[YARG] %u s: %u frames drawn, %u system calls, %d files open (most %d)", ticks * 5, frames,
                          &wine_nx_syscalls ? __atomic_load_n( &wine_nx_syscalls, __ATOMIC_RELAXED ) : 0,
                          open_files, most_files );
            }
        }
        if (quiet && !(quiet % 12)) reported = min( reported, 2 );
#endif
        if (quiet >= 2 && reported < 3)
        {
""")
# The first calls of each kind, and later the ones that fail, up to a limit.
SIGNAL = "dlls/ntdll/unix/signal_arm64.c"
edit(SIGNAL, """    arg_bytes = table->ArgumentTable ? table->ArgumentTable[func_idx] : 0;

    if (trace_syscall)
""", """    arg_bytes = table->ArgumentTable ? table->ArgumentTable[func_idx] : 0;

#ifdef YARG_NX2
    static unsigned int traced[0x4000];
    BOOL verbose_syscall = trace_syscall;
    if (trace_syscall && (__atomic_load_n( &traced[syscall_id & 0x3fff], __ATOMIC_RELAXED ) >= 100 ||
                          __atomic_fetch_add( &traced[syscall_id & 0x3fff], 1, __ATOMIC_RELAXED ) >= 100))
        trace_syscall = FALSE;
#endif
    if (trace_syscall)
""")
edit(SIGNAL, """        result = ((syscall_func_16)handler)(x0,x1,x2,x3,x4,x5,x6,x7,
                                           a8,a9,a10,a11,a12,a13,a14,a15);
    }

    if (trace_syscall)
""", """        result = ((syscall_func_16)handler)(x0,x1,x2,x3,x4,x5,x6,x7,
                                           a8,a9,a10,a11,a12,a13,a14,a15);
    }

#ifdef YARG_NX2
    /* Results of win32u's calls (table 1) are values, not a status. */
    if (verbose_syscall && !trace_syscall && !table_idx && (unsigned int)result >> 30 == 3)
    {
        static unsigned int failures[0x1000];
        trace_syscall = __atomic_fetch_add( &failures[func_idx], 1, __ATOMIC_RELAXED ) < 100;
    }
#endif
    if (trace_syscall)
""")

CMAKE = "horizon-wine/CMakeLists.txt"

# ---- build: OunceVK, kaiHEN and the system call guard ----------------------

# OunceVK is one archive: EGL, OpenGL (Zink) and Vulkan, with nothing beside it.
edit(CMAKE, """    foreach(lib EGL GL glapi vulkan mesa_util_c11 blake3 mesa_util mesa_util_simd xmlconfig)
        if(NOT EXISTS""", """    set(mesa_archives EGL GL glapi vulkan mesa_util_c11 blake3 mesa_util mesa_util_simd xmlconfig)
    if(YARG_NX2)
        set(mesa_archives ouncevk-gl)
    endif()
    foreach(lib ${mesa_archives})
        if(NOT EXISTS""")
edit(CMAKE, """    foreach(lib EGL GL glapi vulkan mesa_util_c11 blake3 mesa_util mesa_util_simd xmlconfig)
        list(APPEND""", """    foreach(lib ${mesa_archives})
        list(APPEND""")
edit(CMAKE, """    ${SWITCH_EGL} ${SWITCH_GLAPI} ${SWITCH_DRM_NOUVEAU} stdc++ nx m)
""", """    ${SWITCH_EGL} ${SWITCH_GLAPI} ${SWITCH_DRM_NOUVEAU} stdc++ ${YARG_NX2_LIBNX} m)
""")
# ounce_core is libounce without its own malloc: native_heap.c wraps newlib's.
edit(CMAKE, """project(wine_nx_probe LANGUAGES C CXX ASM)
""", """project(wine_nx_probe LANGUAGES C CXX ASM)

option(YARG_NX2 "Build for Switch 2, to start YARG" OFF)
set(YARG_NX2_LIBNX nx)
if(YARG_NX2)
    set(YARG_NX2_LIBNX ounce_core)
endif()
""")
edit(CMAKE, """target_link_options(wine-nx-runtime PRIVATE -Wl,--gc-sections -Wl,--wrap=svcCreateThread
""", """if(YARG_NX2)
    # libkaihen.a only names this object file, and CMake may name a library twice.
    set(KAIHEN_JIT "$ENV{DEVKITPRO}/portlibs/switch2/lib/kaihen-jit.o")
    set_source_files_properties("${KAIHEN_JIT}" PROPERTIES EXTERNAL_OBJECT ON)
    target_sources(wine-nx-runtime PRIVATE "${CMAKE_CURRENT_BINARY_DIR}/svc_guard.c" source/gpu_trace.c source/open_files.c source/fex_heap.c source/code_map.c source/last_trace.c source/vk_keep.c source/nx_keyboard.c source/yarg_settings.c "${KAIHEN_JIT}")
    # The devkit's kaiHEN headers are older than its plugin commands.
    set_source_files_properties(source/last_trace.c PROPERTIES INCLUDE_DIRECTORIES "$ENV{DEVKITPRO}/../kaihen/libkaihen/include")
    include("${CMAKE_CURRENT_BINARY_DIR}/svc_guard.cmake")
    # gpu_trace.c names its functions in TRACE( name, ... ).
    file(STRINGS "${CMAKE_CURRENT_SOURCE_DIR}/source/gpu_trace.c" gpu_calls REGEX "^TRACE[(] [a-zA-Z0-9]+,")
    foreach(call ${gpu_calls})
        string(REGEX MATCH "^TRACE[(] ([a-zA-Z0-9]+)," ignored "${call}")
        target_link_options(wine-nx-runtime PRIVATE "-Wl,--wrap=${CMAKE_MATCH_1}")
    endforeach()
endif()
target_link_options(wine-nx-runtime PRIVATE -Wl,--gc-sections -Wl,--wrap=svcCreateThread
""")
edit(CMAKE, """--create "Autorun" "ticoverse.com" "0.0.1" """, """--create "YARG" "fernandocrl" "0.1" """)

# Which FEX module is on the card: the port has its own, see fex/apply.py.
edit(RUNTIME, """        wine_nx_fex_active = 1;
#else
""", """        wine_nx_fex_active = 1;
#ifdef YARG_NX2
        {
            struct stat fex_info;

            if (!stat( cpu_module, &fex_info ))
                log_line( "[YARG] FEX module %s: %lld bytes", cpu_module, (long long)fex_info.st_size );
        }
#endif
#else
""")


# The port's FEX module says in the log how far its start has come. Interface 4
# has the function for that, so a module and a runtime of different builds stop
# with a message.
ABI = "horizon-wine/fex/unixlib.h"
edit(ABI, "#define WINE_NX_FEX_ABI_VERSION 3\n", "#define WINE_NX_FEX_ABI_VERSION 4\n")
edit(ABI, "#define WINE_NX_FEX_PROTECT_CODE 15\n", "#define WINE_NX_FEX_PROTECT_CODE 15\n#define WINE_NX_FEX_MARK 16\n")
edit(ABI, "struct wine_nx_fex_query { uint32_t version, size; };\n",
     "struct wine_nx_fex_query { uint32_t version, size; };\nstruct wine_nx_fex_mark { uint64_t text, value; };\n")
UNIX = "horizon-wine/source/fex_unix.c"
edit(UNIX, """static NTSTATUS unsupported( void *args )
""", """extern void wine_nx_runtime_trace( const char *msg );

static NTSTATUS mark( void *args )
{
    const struct wine_nx_fex_mark *p = args;
    char line[160];

    snprintf( line, sizeof(line), "[FEX] %s %#llx", (const char *)(ULONG_PTR)p->text, (unsigned long long)p->value );
    wine_nx_runtime_trace( line );
    return STATUS_SUCCESS;
}

static NTSTATUS unsupported( void *args )
""")
edit(UNIX, "#include <pthread.h>\n#include <stdlib.h>\n", "#include <pthread.h>\n#include <stdio.h>\n#include <stdlib.h>\n")
edit(UNIX, """    struct wine_nx_fex_query *p = args;
""", """    struct wine_nx_fex_query *p = args;
    char line[96];

    snprintf( line, sizeof(line), "[FEX] the module has interface %u, this runtime %u", p ? p->version : 0, WINE_NX_FEX_ABI_VERSION );
    wine_nx_runtime_trace( line );
""")
edit(UNIX, "heap_free, protect_code\n};", "heap_free, protect_code, mark\n};")
# x86 code reads the shared data at its Windows address, which only works without
# exceptions if the page is there.
edit(RUNTIME, """    log_line( "[INIT] shared data clock initialized" );
""", """    log_line( "[INIT] shared data clock initialized" );
#ifdef YARG_NX2
    {
        extern struct _KUSER_SHARED_DATA *user_shared_data;

        log_line( "[YARG] shared data page at %p; Windows programs read it at 0x7ffe0000", (void *)user_shared_data );
    }
#endif
""")


# Mono writes over its own code. Without the checks FEX goes on with the old translation.
edit("horizon-wine/source/fex_options.h", """      0, 0, 3, { "none", "mtrack", "full" }, { "None", "MTrack", "Full" } },
""", """      0, 1, 3, { "none", "mtrack", "full" }, { "None", "MTrack", "Full" } },
""")
edit(RUNTIME, """        if (option->id == NX_FEX_TSO) tso =""", """        if (option->id == NX_FEX_SMC) log_line( "[FEX] checks for changed code: %s", value );
        if (option->id == NX_FEX_TSO) tso =""")


# Names each DLL as it is set up and once that is over (the loader's own trace lines).
edit(RUNTIME, """{ "iphlpapi", "secur32", "winsock" };""", """{ "iphlpapi", "module", "secur32", "winsock" };""")


# ---- one GPU session --------------------------------------------------------

# A Switch 2 program has one GPU session at a time, and libounce's text console
# holds one of its own. It has to be closed before OunceVK opens the card.
edit(RUNTIME, """        consoleExit( NULL );
        wine_nx_console_active = 0;
    }
    pthread_mutex_unlock( &wine_nx_fb_mutex );
}

/* Whether the compositor""", """        consoleExit( NULL );
        wine_nx_console_active = 0;
    }
    pthread_mutex_unlock( &wine_nx_fb_mutex );
}

#ifdef YARG_NX2
/* Before the first use of OpenGL or Vulkan. */
void yarg_nx2_gpu_prepare(void)
{
    extern void yarg_nx2_gpu_trace_start(void);
    static pthread_mutex_t mutex = PTHREAD_MUTEX_INITIALIZER;
    static int done;

    pthread_mutex_lock( &mutex );
    if (!done)
    {
        log_line( "[GPU] closing the text console (%s)", wine_nx_console_active ? "open" : "closed already" );
        wine_nx_screen_leave_console();
        yarg_nx2_gpu_trace_start();
        log_line( "[GPU] the graphics card is free" );
        done = 1;
    }
    pthread_mutex_unlock( &mutex );
}
#endif

/* Whether the compositor""")
OPENGL = "dlls/win32u/opengl.c"
edit(OPENGL, """    init_enabled_extensions();

    if (egl_init( &driver_funcs )) TRACE""", """    init_enabled_extensions();

#ifdef YARG_NX2
    extern void yarg_nx2_gpu_prepare(void) __attribute__((weak));
    extern void yarg_nx2_gpu_step( const char * ) __attribute__((weak));
#define GPU_STEP(text) do { if (yarg_nx2_gpu_step) yarg_nx2_gpu_step( text ); } while (0)
    if (yarg_nx2_gpu_prepare) yarg_nx2_gpu_prepare();
#else
#define GPU_STEP(text) do { } while (0)
#endif
    GPU_STEP( "OpenGL: the library" );
    if (egl_init( &driver_funcs )) TRACE""")
edit(OPENGL, """    init_egl_platforms( &display_funcs, driver_funcs );

    formats""", """    GPU_STEP( "OpenGL: the display" );
    init_egl_platforms( &display_funcs, driver_funcs );

    GPU_STEP( "OpenGL: the pixel formats" );
    formats""")
edit(OPENGL, """    global_context = internal_context_create();
""", """    GPU_STEP( formats_count ? "OpenGL: a context" : "OpenGL: a context, without any pixel format" );
    global_context = internal_context_create();
    GPU_STEP( "OpenGL: using the context" );
""")
edit(OPENGL, """            init_device_info( egl, &display_funcs );
    }
}
""", """            init_device_info( egl, &display_funcs );
    }
    GPU_STEP( "OpenGL: ready" );
}
""")
edit("dlls/win32u/vulkan.c", """        static int static_vulkan;

""", """        static int static_vulkan;
#ifdef YARG_NX2
        extern void yarg_nx2_gpu_prepare(void) __attribute__((weak));

        if (yarg_nx2_gpu_prepare) yarg_nx2_gpu_prepare();
#endif

""")


# Windows programs read a page at 0x7ffe0000. The console puts a process's memory
# regions somewhere else each time a program is opened from HOME, now and then
# over that page, and then Wine ends without a word. An NRO started from the
# same menu gets the same places, so only closing the menu helps.
edit(RUNTIME, """static void stall_watch( void *arg )
{
""", """#ifdef YARG_NX2
static int yarg_nx2_shared_page_taken(void)
{
    static const struct { u32 address, size; const char *name; } regions[] =
    {
        { InfoType_HeapRegionAddress, InfoType_HeapRegionSize, "heap" },
        { InfoType_AliasRegionAddress, InfoType_AliasRegionSize, "alias" },
    };
    const u64 page = 0x7ffe0000;
    MemoryInfo info;
    u32 page_info;
    int i;

    for (i = 0; i < 2; i++)
    {
        u64 address, size;

        if (R_FAILED( svcGetInfo( &address, regions[i].address, CUR_PROCESS_HANDLE, 0 ) ) ||
            R_FAILED( svcGetInfo( &size, regions[i].size, CUR_PROCESS_HANDLE, 0 ) )) continue;
        if (address >= page + 0x1000 || page >= address + size) continue;
        log_line( "[YARG] the %s region %#llx+%#llx covers the page at 0x7ffe0000", regions[i].name,
                  (unsigned long long)address, (unsigned long long)size );
        return 1;
    }
    if (R_SUCCEEDED( svcQueryMemory( &info, &page_info, page ) ) && (info.type & MemState_Type) != MemType_Unmapped)
    {
        log_line( "[YARG] memory of type %#x is at 0x7ffe0000", info.type );
        return 1;
    }
    return 0;
}

static void yarg_nx2_ask_for_restart(void)
{
    PadState pad;

    log_line( "[YARG] cannot start with this memory layout; asking for a restart" );
    printf( "\\x1b[2J\\x1b[4;4HYARG can't start this time." );
    printf( "\\x1b[6;4HThe console picked a memory layout that Windows games can't use." );
    printf( "\\x1b[7;4HIt picks a new one each time the homebrew menu is opened." );
    printf( "\\x1b[9;4H1. Press HOME" );
    printf( "\\x1b[10;4H2. Press X on this software and choose Close" );
    printf( "\\x1b[11;4H3. Open the homebrew menu again and start YARG" );
    printf( "\\x1b[13;4H(+ goes back to the menu, but YARG won't start from there)" );
    padConfigureInput( 1, HidNpadStyleSet_NpadStandard );
    padInitializeDefault( &pad );
    while (appletMainLoop())
    {
        padUpdate( &pad );
        if (padGetButtonsDown( &pad ) & HidNpadButton_Plus) break;
        consoleUpdate( NULL );
        svcSleepThread( 16000000 );
    }
}
#endif

static void stall_watch( void *arg )
{
""")


# ---- sound: calls that Wine requires to succeed ---------------------------
# mmdevapi asserts that every driver call returns success. A refused
# process_detach ended the program when the game released the sound system.
# The other two start with result = E_NOTIMPL, which the program then gets.

AUDIO = "horizon-wine/source/audio_unix.c"

edit(AUDIO, """static NTSTATUS nx_process_attach(void *args) { (void)args; return STATUS_SUCCESS; }
""", """static NTSTATUS nx_process_attach(void *args) { (void)args; return STATUS_SUCCESS; }
#ifdef __SWITCH2__
/* audout stays open: the driver can be loaded again. */
static NTSTATUS nx_process_detach(void *args) { (void)args; return STATUS_SUCCESS; }
static NTSTATUS nx_keep_result(void *args) { (void)args; return STATUS_SUCCESS; }
#else
#define nx_process_detach nx_not_implemented
#define nx_keep_result nx_not_implemented
#endif
""")

for table, first in (("nx_get_endpoint_ids", "nx_is_format_supported"),
                     ("nx_wow64_get_endpoint_ids", "nx_wow64_is_format_supported")):
    edit(AUDIO, f"    nx_process_attach, nx_not_implemented, nx_process_attach, nx_process_attach, {table},\n",
         f"    nx_process_attach, nx_process_detach, nx_process_attach, nx_process_attach, {table},\n")
    edit(AUDIO, f"    nx_release_capture_buffer, {first}, nx_not_implemented,\n",
         f"    nx_release_capture_buffer, {first}, nx_keep_result,\n")
edit(AUDIO, "    nx_set_volumes, nx_set_event_handle, nx_not_implemented, nx_test_connect, nx_is_started,\n",
     "    nx_set_volumes, nx_set_event_handle, nx_keep_result, nx_test_connect, nx_is_started,\n")
edit(AUDIO, "    nx_wow64_set_event_handle, nx_not_implemented, nx_wow64_test_connect, nx_is_started,\n",
     "    nx_wow64_set_event_handle, nx_keep_result, nx_wow64_test_connect, nx_is_started,\n")

# ---- Vulkan: extensions that the driver does not list ---------------------
# win32u always adds VK_KHR_external_memory. It is core since Vulkan 1.1 and
# OunceVK does not list it on Switch 2, so vkCreateDevice refused it.

edit("dlls/win32u/vulkan.c", """        device->extensions.has_VK_EXT_swapchain_maintenance1 = 1;

    if (!(extensions = mem_alloc( pool, sizeof(device->extensions) * 8 * sizeof(*extensions) ))) return VK_ERROR_OUT_OF_HOST_MEMORY;
""", """        device->extensions.has_VK_EXT_swapchain_maintenance1 = 1;

#ifdef __SWITCH2__
    if (!physical_device->extensions.has_VK_KHR_external_memory)
        device->extensions.has_VK_KHR_external_memory = 0;
#define USE_VK_EXT(x) if (device->extensions.has_ ## x && !physical_device->extensions.has_ ## x) \\
        nx_vk_trace( "[NXVK] the driver does not list %s", #x );
    ALL_VK_DEVICE_EXTS
#undef USE_VK_EXT
#endif

    if (!(extensions = mem_alloc( pool, sizeof(device->extensions) * 8 * sizeof(*extensions) ))) return VK_ERROR_OUT_OF_HOST_MEMORY;
""")

edit("dlls/win32u/vulkan.c", """    TRACE( "Created device %p, host_device %p.\\n", device, device->host.device );
""", """    TRACE( "Created device %p, host_device %p.\\n", device, device->host.device );
#ifdef __SWITCH2__
    nx_vk_trace( "[NXVK] device created with %u extensions", create_info->enabledExtensionCount );
#endif
""")


# ---- Vulkan: the game's window surface ------------------------------------
# OunceVK's linked vkCreateViSurfaceNN looks the real function up through the
# instance created last, and jumps to address 0 when that one was destroyed.
# vkGetInstanceProcAddr with the surface's own instance always finds it.

edit(VULKAN, """    if ((res = wine_nx_vkCreateViSurfaceNN( instance->host.instance, &info, NULL, handle )))
""", """#ifdef __SWITCH2__
    {
        extern PFN_vkVoidFunction yarg_nx2_instance_proc( VkInstance instance, const char *name )
            __asm__("vkGetInstanceProcAddr");
        __typeof__(&wine_nx_vkCreateViSurfaceNN) create =
            (__typeof__(create))yarg_nx2_instance_proc( instance->host.instance, "vkCreateViSurfaceNN" );

        if (!create) nx_log( "[NXVK] the instance has no vkCreateViSurfaceNN" );
        res = create ? create( instance->host.instance, &info, NULL, handle ) : VK_ERROR_EXTENSION_NOT_PRESENT;
    }
    if (res)
#else
    if ((res = wine_nx_vkCreateViSurfaceNN( instance->host.instance, &info, NULL, handle )))
#endif
""")

# OunceVK's swapchains are R8G8B8A8 without storage use, which Wine's scaling
# needs. The display scales instead: the window gets the size of the swapchain.

edit(RUNTIME, """/* The OpenGL surface is destroyed; the framebuffer or the compositor may take
 * the screen back. */
""", """#ifdef __SWITCH2__
/* win32u's vulkan.c: the size of the images that the screen gets next. */
void yarg_nx2_window_size( unsigned int width, unsigned int height )
{
    Result rc = nwindowSetDimensions( nwindowGetDefault(), width, height );

    log_line( "[NXVK] screen buffers of %ux%u: rc=0x%x", width, height, rc );
}
#endif

/* The OpenGL surface is destroyed; the framebuffer or the compositor may take
 * the screen back. */
""")

edit("dlls/win32u/vulkan.c", """    if (screen->width == extent->width && screen->height == extent->height) return FALSE;
    *host_extent = *screen;
    return TRUE;
""", """    if (screen->width == extent->width && screen->height == extent->height) return FALSE;
#ifdef __SWITCH2__
    {
        extern void yarg_nx2_window_size( unsigned int width, unsigned int height );

        yarg_nx2_window_size( extent->width, extent->height );
        return FALSE;
    }
#endif
    *host_extent = *screen;
    return TRUE;
""")

edit("dlls/win32u/vulkan.c", """static BOOL surface_get_fshack_dpi( struct surface *surface )
{
""", """static BOOL surface_get_fshack_dpi( struct surface *surface )
{
#ifdef __SWITCH2__
    return 0;
#endif
""")

edit("dlls/win32u/vulkan.c", """    if ((res = device->p_vkCreateSwapchainKHR( device->host.device, &create_info_host, NULL, &host_swapchain )))
    {
        free( swapchain );
        return res;
    }
""", """    res = device->p_vkCreateSwapchainKHR( device->host.device, &create_info_host, NULL, &host_swapchain );
#ifdef __SWITCH2__
    nx_vk_trace( "[NXVK] swapchain %ux%u format %d usage %#x mode %d, %u images: result %d",
                 create_info_host.imageExtent.width, create_info_host.imageExtent.height, create_info_host.imageFormat,
                 create_info_host.imageUsage, create_info_host.presentMode, create_info_host.minImageCount, res );
#endif
    if (res)
    {
        free( swapchain );
        return res;
    }
""")


# --- Build 14 ---------------------------------------------------------------

# RO keeps 3584 mappings for the program, and 64 KB commits used them all up.
MMAN = "dlls/ntdll/unix/horizon_mman.h"

edit(MMAN, """#define HORIZON_COMMIT_CHUNK ((size_t)0x10000)
""", """#define HORIZON_COMMIT_CHUNK ((size_t)0x10000)
#ifdef __SWITCH2__
/* RO keeps a limited number of mappings for a program, whatever their size. */
#define YARG_NX2_COMMIT_CHUNK ((size_t)0x100000)
extern int horizon_decommit( void *start, size_t size );
#endif
""")

edit(HORIZON, """                char *chunk_start = (char *)((uintptr_t)start & ~(uintptr_t)(HORIZON_COMMIT_CHUNK - 1));
                char *chunk_end = (char *)(((uintptr_t)protect_end + HORIZON_COMMIT_CHUNK - 1) &
                                           ~(uintptr_t)(HORIZON_COMMIT_CHUNK - 1));

""", """                size_t commit_chunk = HORIZON_COMMIT_CHUNK;
                char *chunk_start, *chunk_end;

#ifdef __SWITCH2__
                /* Not for code: a change to or from it maps the whole chunk again. */
                if (!(prot & PROT_EXEC)) commit_chunk = YARG_NX2_COMMIT_CHUNK;
            commit_again:
#endif
                chunk_start = (char *)((uintptr_t)start & ~(uintptr_t)(commit_chunk - 1));
                chunk_end = (char *)(((uintptr_t)protect_end + commit_chunk - 1) &
                                     ~(uintptr_t)(commit_chunk - 1));
""")

edit(HORIZON, """                                                 PROT_NONE, TRUE ))
                {
""", """                                                 PROT_NONE, TRUE ))
                {
#ifdef __SWITCH2__
                    if (errno == ENOMEM && commit_chunk != HORIZON_COMMIT_CHUNK)
                    {
                        commit_chunk = HORIZON_COMMIT_CHUNK;
                        goto commit_again;
                    }
#endif
""")

edit(HORIZON, """    while ((mapping = find_overlap_mapping( start, end - start )))
    {
        char *mapping_start = mapping->addr;
""", """    while ((mapping = find_overlap_mapping( start, end - start )))
    {
#ifdef __SWITCH2__
        merge_backing_pieces( mapping, end );
#endif
        char *mapping_start = mapping->addr;
""")

edit(HORIZON, """static int split_backing_mapping( struct horizon_mapping *mapping, char *start, size_t size )
{
""", """#ifdef __SWITCH2__
/* Joins the pieces that permission changes split a mapping into, as far as
 * end, for unmapping them together. RO unmaps only whole mappings, so each
 * piece on its own maps the rest again. */
static void merge_backing_pieces( struct horizon_mapping *mapping, char *end )
{
    if (!mapping->backing || mapping->reservation || mapping->section ||
        mapping->section_state != SECTION_NONE) return;
    for (;;)
    {
        char *next_start = (char *)mapping->addr + mapping->size;
        struct horizon_mapping *next;

        if (next_start >= end || !(next = find_overlap_mapping( next_start, 1 ))) return;
        if (next->addr != (void *)next_start || (char *)next->addr + next->size > end ||
            next->backing != mapping->backing || next->reservation || next->section ||
            next->section_state != SECTION_NONE ||
            next->source_offset != mapping->source_offset + mapping->size) return;
        list_remove_mapping( next );
        mapping->size += next->size;
        release_backing( next->backing );
        free_mapping( next );
    }
}
#endif

static int split_backing_mapping( struct horizon_mapping *mapping, char *start, size_t size )
{
""")

edit(HORIZON, """/* horizon_region_query over svcQueryMemory. No locks and no tracing: it runs under virtmemLock. */
""", """#ifdef __SWITCH2__
static int add_reservation_mapping_locked( void *start, size_t size );

/* Gives pages up that stay reserved. Unmapping a part of what RO mapped takes
 * the rest away for a moment, and a thread that touches it then ends the
 * program: the console reports no faults to it. So a mapping that is given up
 * whole is unmapped, and part of one is cleared and made inaccessible where it
 * is. Returns -1 with nothing changed for memory of another kind. */
int horizon_decommit( void *addr, size_t size )
{
    char *start = addr, *end = start + size, *at;
    struct horizon_mapping *mapping;
    int ret = 0;

    pthread_mutex_lock( &mapping_mutex );
    for (at = start; at < end; at = (char *)mapping->addr + mapping->size)
    {
        if (!(mapping = find_overlap_mapping( at, end - at )) || (char *)mapping->addr > at ||
            mapping->section || mapping->section_state != SECTION_NONE || mapping->file ||
            (mapping->reservation ? mapping->prot != PROT_NONE :
             !mapping->backing || mapping->backing->fd != -1 || (mapping->prot & PROT_EXEC)))
        {
            pthread_mutex_unlock( &mapping_mutex );
            return -1;
        }
    }
    for (at = start; at < end && !ret;)
    {
        char *piece_end, *whole, *whole_end;

        mapping = find_overlap_mapping( at, end - at );
        piece_end = min( end, (char *)mapping->addr + mapping->size );
        if (mapping->reservation)
        {
            at = piece_end;
            continue;
        }
        whole = mapping->backing->code_addr;
        whole_end = whole + mapping->backing->size;
        if (at == whole && whole_end <= end)
        {
            VirtmemReservation *transition = reserve_fixed_range( whole, whole_end - whole );

            if (!transition) ret = -1;
            else
            {
                if (!(ret = unmap_range_locked( whole, whole_end - whole )))
                {
                    virtmemLock();
                    ret = add_reservation_mapping_locked( whole, whole_end - whole );
                    virtmemUnlock();
                }
                remove_reservation( transition );
            }
            at = whole_end;
            continue;
        }
        if (!(mapping = split_backing_mapping_metadata( mapping, at, piece_end - at )) ||
            protect_code_mapping( mapping, PROT_READ | PROT_WRITE )) ret = -1;
        else
        {
            memset( at, 0, piece_end - at );
            ret = protect_code_mapping( mapping, PROT_NONE );
        }
        at = piece_end;
    }
    pthread_mutex_unlock( &mapping_mutex );
    if (ret) horizon_trace( "[HMAP] decommit failed range=%p/0x%lx errno=%d", addr, (unsigned long)size, errno );
    return ret;
}
#endif

/* horizon_region_query over svcQueryMemory. No locks and no tracing: it runs under virtmemLock. */
""")

edit(VIRTUAL, """    if (host_start < host_end) anon_mmap_fixed( host_start, host_end - host_start, PROT_NONE, 0 );
    set_page_vprot_bits( base, size, 0, VPROT_COMMITTED );
""", """#ifdef __SWITCH2__
    if (host_start < host_end && horizon_decommit( host_start, host_end - host_start ))
#else
    if (host_start < host_end)
#endif
        anon_mmap_fixed( host_start, host_end - host_start, PROT_NONE, 0 );
    set_page_vprot_bits( base, size, 0, VPROT_COMMITTED );
""")

# Unity draws in linear colour and takes only sRGB formats. The driver offers
# R8G8B8A8_UNORM alone, whose images hold the same bytes: offer both, and make
# the images as the driver wants them. Unity's views say sRGB themselves.
edit("dlls/win32u/vulkan.c", """    struct vulkan_instance *instance = physical_device->instance;

    return instance->p_vkGetPhysicalDeviceSurfaceFormatsKHR( physical_device->host.physical_device,
""", """    struct vulkan_instance *instance = physical_device->instance;

#ifdef __SWITCH2__
    static const VkSurfaceFormatKHR offered[] =
    {
        { VK_FORMAT_R8G8B8A8_UNORM, VK_COLOR_SPACE_SRGB_NONLINEAR_KHR },
        { VK_FORMAT_R8G8B8A8_SRGB, VK_COLOR_SPACE_SRGB_NONLINEAR_KHR },
    };
    uint32_t host_count = 0, room = *format_count;
    VkResult res = instance->p_vkGetPhysicalDeviceSurfaceFormatsKHR( physical_device->host.physical_device,
                                                                      surface->obj.host.surface, &host_count, NULL );

    if (res) return res;
    *format_count = ARRAY_SIZE(offered);
    if (!formats) return VK_SUCCESS;
    if (room < *format_count) *format_count = room;
    memcpy( formats, offered, *format_count * sizeof(*formats) );
    return *format_count < ARRAY_SIZE(offered) ? VK_INCOMPLETE : VK_SUCCESS;
#endif
    return instance->p_vkGetPhysicalDeviceSurfaceFormatsKHR( physical_device->host.physical_device,
""")
edit("dlls/win32u/vulkan.c", """    if (!instance->p_vkGetPhysicalDeviceSurfaceFormats2KHR)
    {
        VkSurfaceFormatKHR *surface_formats;
""", """#ifdef __SWITCH2__
    /* Through the function above, for the format it adds. */
    if (TRUE)
#else
    if (!instance->p_vkGetPhysicalDeviceSurfaceFormats2KHR)
#endif
    {
        VkSurfaceFormatKHR *surface_formats;
""")
edit("dlls/win32u/vulkan.c", """    res = device->p_vkCreateSwapchainKHR( device->host.device, &create_info_host, NULL, &host_swapchain );
#ifdef __SWITCH2__
    nx_vk_trace( "[NXVK] swapchain %ux%u format %d usage %#x mode %d, %u images: result %d",
                 create_info_host.imageExtent.width, create_info_host.imageExtent.height, create_info_host.imageFormat,
""", """#ifdef __SWITCH2__
    if (create_info_host.imageFormat == VK_FORMAT_R8G8B8A8_SRGB) create_info_host.imageFormat = VK_FORMAT_R8G8B8A8_UNORM;
#endif
    res = device->p_vkCreateSwapchainKHR( device->host.device, &create_info_host, NULL, &host_swapchain );
#ifdef __SWITCH2__
    nx_vk_trace( "[NXVK] swapchain %ux%u format %d as %d usage %#x mode %d, %u images: result %d",
                 create_info_host.imageExtent.width, create_info_host.imageExtent.height, create_info->imageFormat,
                 create_info_host.imageFormat,
""")


# --- Build 15 ---------------------------------------------------------------

# The driver gives the screen to one swapchain, and Wine's own picture, drawn
# through OpenGL, never lets go of its one: with the picture's context destroyed
# too (build 14) the program ended inside the driver. A game that draws with
# Vulkan gets the screen first instead, and Wine's windows are not shown.
edit(RUNTIME, """/* Take the screen from the text console and bring up a linear framebuffer. */
int wine_nx_fb_init(void)
{
    Result rc;
    if (wine_nx_fb_ready) return 0;
""", """#ifdef YARG_NX2
static int yarg_nx2_screen_for_vulkan;
#endif

/* Take the screen from the text console and bring up a linear framebuffer. */
int wine_nx_fb_init(void)
{
    Result rc;
    if (wine_nx_fb_ready) return 0;
#ifdef YARG_NX2
    if (yarg_nx2_screen_for_vulkan) return -1;
#endif
""")
edit(RUNTIME, """    chars = strlen( current_dir ) + 1;
    chars += strlen( dll_path ) + 1;
""", """#ifdef YARG_NX2
    if (strstr( cmdline_str, "-force-vulkan" ))
    {
        extern void yarg_nx2_keep_screen_for_vulkan(void);
        yarg_nx2_keep_screen_for_vulkan();
    }
#endif
    chars = strlen( current_dir ) + 1;
    chars += strlen( dll_path ) + 1;
""")
edit(RUNTIME, """/* Stop driving the text console, which shares the NWindow; for the compositor. */
""", """#ifdef YARG_NX2
void yarg_nx2_keep_screen_for_vulkan(void)
{
    yarg_nx2_screen_for_vulkan = 1;
    wine_nx_compositor_mode = 0;
    log_line( "[YARG] the screen is kept for the game's Vulkan; Wine's windows are not shown" );
}
#endif

/* Stop driving the text console, which shares the NWindow; for the compositor. */
""")


edit("dlls/win32u/vulkan.c", """        if (swapchain->nx_loupe) nx_loupe_free( device, swapchain->nx_loupe );
    }
#endif
    device->p_vkDestroySwapchainKHR( device->host.device, swapchain->obj.host.swapchain, NULL );
""", """        if (swapchain->nx_loupe) nx_loupe_free( device, swapchain->nx_loupe );
    }
#endif
#ifdef __SWITCH2__
    nx_vk_trace( "[NXVK] destroying swapchain %p", swapchain );
#endif
    device->p_vkDestroySwapchainKHR( device->host.device, swapchain->obj.host.swapchain, NULL );
#ifdef __SWITCH2__
    nx_vk_trace( "[NXVK] swapchain %p destroyed", swapchain );
#endif
""")
edit("dlls/win32u/vulkan.c", """                                              semaphore ? semaphore->host.semaphore : 0, fence ? fence->host.fence : 0,
                                              image_index );
""", """                                              semaphore ? semaphore->host.semaphore : 0, fence ? fence->host.fence : 0,
                                              image_index );
#ifdef __SWITCH2__
    {
        static unsigned int acquires, failures;

        if (res ? __atomic_add_fetch( &failures, 1, __ATOMIC_RELAXED ) <= 32 :
                  __atomic_add_fetch( &acquires, 1, __ATOMIC_RELAXED ) <= 4)
            nx_vk_trace( "[NXVK] acquired image %u: result %d", *image_index, res );
    }
#endif
""")


# --- Build 16 ---------------------------------------------------------------

# The card opens some folders as files too: one whose archive mark is set, as
# unpacking on a PC can leave it, is a "concatenation file" to the console. The
# song folder "Guitar Hero II" was such a one: listed as a folder, opened as a
# file, so that nothing could be listed in it.
edit(HORIZON, """        else if (!(stored_name = strdup( filename ))) reply.header.error = HORIZON_STATUS_NO_MEMORY;
    }

    if (!reply.header.error)
    {
        pthread_mutex_lock( &horizon_server_objects_mutex );
        if ((entry = horizon_server_create_handle_locked( HORIZON_SERVER_OBJECT_FILE )))
        {
            entry->object->file_fd = fd;
""", """#ifdef YARG_NX2
        else
        {
            struct stat st;

            if (!stat( filename, &st ) && S_ISDIR( st.st_mode ))
            {
                static LONG reported;
                DIR *dir;

                close( fd );
                fd = -1;
                if (__atomic_add_fetch( &reported, 1, __ATOMIC_RELAXED ) <= 16)
                {
                    char text[448];

                    snprintf( text, sizeof(text), "[YARG] folder the card also opens as a file: %s", filename );
                    wine_nx_runtime_trace( text );
                }
                if (!(dir = opendir( filename ))) reply.header.error = horizon_server_errno_status( errno );
                else
                {
                    closedir( dir );
                    reply.header.error = horizon_directory_open_status( request->options, flags );
                }
                if (!reply.header.error) is_dir = 1;
            }
            if (!reply.header.error && !(stored_name = strdup( filename )))
                reply.header.error = HORIZON_STATUS_NO_MEMORY;
        }
#else
        else if (!(stored_name = strdup( filename ))) reply.header.error = HORIZON_STATUS_NO_MEMORY;
#endif
    }

    if (!reply.header.error)
    {
        pthread_mutex_lock( &horizon_server_objects_mutex );
        if ((entry = horizon_server_create_handle_locked( HORIZON_SERVER_OBJECT_FILE )))
        {
            entry->object->file_fd = fd;
""")

# Unity asks XInput for its pads once, as it starts, and never again unless a
# device arrives. A pad that is asleep or being swapped then is lost for the
# whole run, so player 1's is always there and rests while none is connected.
XINPUT = "horizon-wine/source/xinput_unix.c"
edit(XINPUT, """        params->connected = 1;
        params->state.dwPacketNumber = packet;
        params->state.Gamepad = gamepad;
    }
""", """        params->connected = 1;
        params->state.dwPacketNumber = packet;
        params->state.Gamepad = gamepad;
    }
#ifdef YARG_NX2
    else
    {
        memset( &gamepad, 0, sizeof(gamepad) );
        if (memcmp( &gamepad, &last_gamepad, sizeof(gamepad) ))
        {
            last_gamepad = gamepad;
            packet++;
        }
        params->connected = 1;
        params->state.dwPacketNumber = packet;
        params->state.Gamepad = gamepad;
    }
    {
        extern void wine_nx_runtime_trace( const char *msg );
        static int last_connected = -1, pressed;
        const int now = padIsConnected( &pad );
        char text[160];

        if (now != last_connected)
        {
            last_connected = now;
            snprintf( text, sizeof(text), "[YARG] the game reads the controller: %s, style %#x",
                      now ? "connected" : "none connected", (unsigned int)padGetStyleSet( &pad ) );
            wine_nx_runtime_trace( text );
        }
        if (pressed < 8 && (padGetButtonsDown( &pad ) & 0xffffull))
        {
            pressed++;
            snprintf( text, sizeof(text), "[YARG] controller button %#llx, given to the game as %#x",
                      (unsigned long long)padGetButtonsDown( &pad ), params->state.Gamepad.wButtons );
            wine_nx_runtime_trace( text );
        }
    }
#endif
""")
edit(XINPUT, "#include <string.h>\n", "#include <stdio.h>\n#include <string.h>\n")

# What is queued still arrives as WM_INPUT, which Unity reads too; an error here
# made it write a line to its log each time.
edit("dlls/win32u/rawinput.c", """    /* with old WOW64 mode we didn't go through the WOW64 thunks, patch the header size here */
    if (NtCurrentTeb()->WowTebOffset) header_size = sizeof(RAWINPUTHEADER64);

    thread_info = get_user_thread_info();
""", """#ifdef __SWITCH2__
    /* The in-process server has no get_rawinput_buffer. */
    *data_size = 0;
    return 0;
#endif

    /* with old WOW64 mode we didn't go through the WOW64 thunks, patch the header size here */
    if (NtCurrentTeb()->WowTebOffset) header_size = sizeof(RAWINPUTHEADER64);

    thread_info = get_user_thread_info();
""")

# Waiting for the card at every line cost minutes of the start. The lines that
# tell where a run ended still do; the flusher saves the others within 200 ms.
edit(RUNTIME, """        /* System calls are too many to wait for the card at each; the flusher sees to them. */
        if (strncmp( line, "[SYSCALL]", 9 )) fsync( fileno( log_file ) );
""", """        if (!log_flusher_running || !strncmp( line, "[YARG]", 6 ) || !strncmp( line, "[NXVK]", 6 ) ||
            !strncmp( line, "[GPU]", 5 ) || log_line_is_urgent( line )) fsync( fileno( log_file ) );
""")


# --- Build 17 ---------------------------------------------------------------

# SuspendThread finds a thread through this table. YARG's song scan starts more
# threads than it held (each Windows thread takes two places), and Mono's memory
# cleanup, which pauses every thread, then waited forever for one not in it.
PROFILE = "horizon-wine/source/thread_profile.c"
edit(PROFILE, "#define NX_PROF_MAX_THREADS  128\n", "#define NX_PROF_MAX_THREADS  1024\n")
# Too large now for the stacks of the threads that report; one thread calls each.
edit(PROFILE, "    struct nx_prof_row rows[NX_PROF_MAX_THREADS], row;\n",
     "    static struct nx_prof_row rows[NX_PROF_MAX_THREADS];\n    struct nx_prof_row row;\n")
edit(PROFILE, "    struct nx_balance_thread balance[NX_PROF_MAX_THREADS];\n"
     "    unsigned int loads[NX_PROF_MAX_THREADS], owner[NX_PROF_MAX_THREADS], core_ids[NX_BALANCE_MAX_CORES];\n",
     "    static struct nx_balance_thread balance[NX_PROF_MAX_THREADS];\n"
     "    static unsigned int loads[NX_PROF_MAX_THREADS], owner[NX_PROF_MAX_THREADS];\n"
     "    unsigned int core_ids[NX_BALANCE_MAX_CORES];\n")
edit(PROFILE, """    }
    pthread_mutex_unlock( &registry_mutex );
}

unsigned int wine_nx_threads_wake( void )
""", """    }
#ifdef YARG_NX2
    else wine_nx_runtime_trace( "[YARG] the thread table is full; a thread cannot be paused" );
#endif
    pthread_mutex_unlock( &registry_mutex );
}

unsigned int wine_nx_threads_wake( void )
""")

# How near the console's own limit the program comes.
edit(HORIZON, """    svcCloseHandle( resource );
    return R_SUCCEEDED(rc) && limit > 0 && used >= limit;
""", """    svcCloseHandle( resource );
#ifdef YARG_NX2
    {
        static s64 told;

        if (R_SUCCEEDED(rc) && used >= told + 32)
        {
            char text[96];

            told = used;
            snprintf( text, sizeof(text), "[YARG] threads: %lld of the %lld the console allows",
                      (long long)used, (long long)limit );
            wine_nx_runtime_trace( text );
        }
    }
#endif
    return R_SUCCEEDED(rc) && limit > 0 && used >= limit;
""")

# YARG's menus take a keyboard from the first screen on, and a controller only
# once a player has it. YARG.wine-nx.txt makes the controller a keyboard; say so.
edit(RUNTIME, """    if (!loaded) log_line( "[INPUT] could not read controller settings" );
""", """    if (!loaded) log_line( "[INPUT] could not read controller settings" );
    log_line( "[YARG] the controller is given to the game as a %s",
              wine_nx_input_profile.mode == INPUT_KEYBOARD_MOUSE ? "keyboard" : "controller" );
""")
edit("dlls/win32u/winnx_drv.c", """    NtUserSendHardwareInput( 0, 0, &input, 0 );
}

static void wine_nx_send_extra_mouse(""", """#ifdef __SWITCH2__
    {
        static int told;
        NTSTATUS status;

        /* Written first too: if the program ends while taking the key, the log shows it. */
        if (told < 12 && &wine_nx_runtime_trace)
        {
            char text[96];

            snprintf( text, sizeof(text), "[YARG] key %#x %s is being sent", event->code, event->down ? "down" : "up" );
            wine_nx_runtime_trace( text );
        }
        status = NtUserSendHardwareInput( 0, 0, &input, 0 );
        if (told < 12 && &wine_nx_runtime_trace)
        {
            char text[96];

            told++;
            snprintf( text, sizeof(text), "[YARG] key %#x %s, result %#x", event->code,
                      event->down ? "down" : "up", (unsigned int)status );
            wine_nx_runtime_trace( text );
        }
    }
#else
    NtUserSendHardwareInput( 0, 0, &input, 0 );
#endif
}

static void wine_nx_send_extra_mouse(""")

# Mono finds null objects by reading through them and catching the CPU fault,
# which the console never hands back to a program, so the first null object
# ends the game. With this option Mono compares with null instead.
edit(RUNTIME, """    "LOCALAPPDATA=C:\\\\users\\\\steamuser\\\\AppData\\\\Local\\0"
""", """    "LOCALAPPDATA=C:\\\\users\\\\steamuser\\\\AppData\\\\Local\\0"
#ifdef __SWITCH2__
    "MONO_DEBUG=explicit-null-checks\\0"
#endif
""")
edit(RUNTIME, """    log_line( "[INIT] Wine NLS/environment ready" );
""", """    log_line( "[INIT] Wine NLS/environment ready" );
#ifdef __SWITCH2__
    log_line( "[YARG] null objects are checked for by the game's Mono, not by CPU faults" );
#endif
""")

# src/open_files.c has room for 8,192 open files instead of 1,024.
edit(HORIZON, """#define HORIZON_FD_CACHE_SLOTS 512
""", """#ifdef YARG_NX2
#define HORIZON_FD_CACHE_SLOTS 2048
#else
#define HORIZON_FD_CACHE_SLOTS 512
#endif
""")


# --- Build 20 ---------------------------------------------------------------

# Wine looks for free addresses knowing its own views only, and tries the next
# place 64 KB further on when one is taken. Each try got its memory, cleared it
# and asked RO before it learnt that. FEX's 64 MB of code lay in the way: up to
# 1024 tries of 40 ms for a large block, with the heap's lock held, while every
# other thread waited for that. Ask the kernel first and go past what is there.
edit("dlls/ntdll/unix/horizon_free_range.h", """#endif /* __WINE_HORIZON_FREE_RANGE_H */
""", """/* Finds what is mapped in [start, start + size): 1 and the lowest such block, or 0. */
static inline int horizon_range_first_mapped( unsigned long long start, unsigned long long size,
                                              horizon_region_query query, void *context,
                                              struct horizon_region *found )
{
    unsigned long long addr = start, end = start + size;

    if (end < start) return 0;
    while (addr < end)
    {
        unsigned long long next;

        if (!query( context, addr, found ) || found->addr > addr) return 0;
        next = found->addr + found->size;
        if (found->type != HORIZON_MEMTYPE_UNMAPPED) return 1;
        if (next <= addr) return 0;  /* the last block, or one that does not contain addr */
        addr = next;
    }
    return 0;
}

/* Makes [start, start + size) look taken in a block that a query for addr gave: the
 * kernel's own regions refuse a program's mappings, and are unmapped where unused. */
static inline void horizon_region_exclude( struct horizon_region *region, unsigned long long addr,
                                           unsigned long long start, unsigned long long size )
{
    const unsigned long long end = start + size, region_end = region->addr + region->size;

    if (addr >= start && addr < end)
    {
        region->addr = start;
        region->size = size;
        region->type = ~0u;
    }
    else if (addr < start && (region_end > start || region_end < region->addr)) region->size = start - region->addr;
    else if (addr >= end && region->addr < end)
    {
        region->size = region_end - end;
        region->addr = end;
    }
}

/* The next place worth a try in the direction of step, whose size is the
 * alignment, a power of two. start itself if nothing is in its way; 0 at the end. */
static inline unsigned long long horizon_next_free_start( unsigned long long start, unsigned long long size,
                                                          long long step, horizon_region_query query, void *context )
{
    const unsigned long long align = step < 0 ? -step : step;
    struct horizon_region found;

    if (!step) return start;
    while (horizon_range_first_mapped( start, size, query, context, &found ))
    {
        if (step < 0)
        {
            if (found.addr < size) return 0;
            start = (found.addr - size) & ~(align - 1);
        }
        else
        {
            const unsigned long long end = found.addr + found.size;

            if (end < found.addr || end + align - 1 < end) return 0;
            start = (end + align - 1) & ~(align - 1);
        }
    }
    return start;
}

#endif /* __WINE_HORIZON_FREE_RANGE_H */
""")
# Build 23b spent 17 s on each 4 MB: the console had put its 12 GB for the heap where
# Wine looks first. They are unmapped, and refuse everything.
edit(HORIZON, """static int add_reservation_mapping_locked( void *start, size_t size )
{
""", """static int horizon_query_usable( void *context, unsigned long long addr, struct horizon_region *region )
{
    int i;

    if (!horizon_query_region( context, addr, region )) return 0;
    for (i = 0; i < horizon_kernel_region_count; i++)
        horizon_region_exclude( region, addr, horizon_kernel_regions[i].addr, horizon_kernel_regions[i].size );
    return 1;
}

void *horizon_next_free_address( void *start, size_t size, ptrdiff_t step )
{
    horizon_load_kernel_regions();
    return (void *)(uintptr_t)horizon_next_free_start( (uintptr_t)start, size, step, horizon_query_usable, NULL );
}

static int add_reservation_mapping_locked( void *start, size_t size )
{
""")
edit(VIRTUAL, """static void* try_map_free_area( void *base, void *end, ptrdiff_t step,
                                void *start, size_t size, int unix_prot )
{
    while (start && base <= start && (char*)start + size <= (char*)end)
    {
""", """#ifdef __SWITCH__
extern void *horizon_next_free_address( void *start, size_t size, ptrdiff_t step );
#endif

static void* try_map_free_area( void *base, void *end, ptrdiff_t step,
                                void *start, size_t size, int unix_prot )
{
    while (start && base <= start && (char*)start + size <= (char*)end)
    {
#ifdef __SWITCH__
        start = horizon_next_free_address( start, size, step );
        if (!start || start < base || (char *)start + size > (char *)end) break;
#endif
""")
# --- Build 21 ---------------------------------------------------------------

# Builds 17 and 20 ended at the same place, between the first and the second
# picture, and a CPU fault leaves no trace. Five times a second for the first
# five minutes, note what each thread called last, what was translated last
# and whether the game holds its threads (its garbage collector does).
edit(SIGNAL, """static __thread unsigned int wine_nx_syscall_sample;
""", """static __thread unsigned int wine_nx_syscall_sample;
#ifdef YARG_NX2
struct wine_nx_last_call { unsigned int tid, id, inside, calls; } wine_nx_last_calls[256];
#endif
""")
edit(SIGNAL, """    unsigned int arg_bytes;
    ULONG_PTR result;
    BOOL trace_syscall =""", """#ifdef YARG_NX2
    /* Two threads whose ids are 1024 apart share a place; the notes may mix them. */
    unsigned int last_tid = HandleToULong( NtCurrentTeb()->ClientId.UniqueThread );
    struct wine_nx_last_call *last_call = &wine_nx_last_calls[(last_tid >> 2) & 255];

    last_call->tid = last_tid;
    last_call->id = syscall_id;
    last_call->calls++;
    __atomic_store_n( &last_call->inside, 1, __ATOMIC_RELEASE );
#endif
    unsigned int arg_bytes;
    ULONG_PTR result;
    BOOL trace_syscall =""")
edit(SIGNAL, """    end_kernel_call( frame, outer );
    horizon_thread_end_point();
    horizon_futex_exit = NULL;
    return result;
""", """    end_kernel_call( frame, outer );
    horizon_thread_end_point();
    horizon_futex_exit = NULL;
#ifdef YARG_NX2
    __atomic_store_n( &last_call->inside, 0, __ATOMIC_RELEASE );
#endif
    return result;
""")
edit(HORIZON, """static void horizon_server_suspend_locked( struct horizon_server_object *object )
{
    unsigned int tries = 0;

""", """unsigned int wine_nx_threads_held, wine_nx_threads_let_go;

static void horizon_server_suspend_locked( struct horizon_server_object *object )
{
    unsigned int tries = 0;

    __atomic_add_fetch( &wine_nx_threads_held, 1, __ATOMIC_RELAXED );
""")
edit(HORIZON, """            horizon_server_stop_request_locked( object, 0, HORIZON_STOP_SUSPEND, 0, NULL );
            horizon_server_let_go_locked( object );
""", """            horizon_server_stop_request_locked( object, 0, HORIZON_STOP_SUSPEND, 0, NULL );
            horizon_server_let_go_locked( object );
            __atomic_add_fetch( &wine_nx_threads_let_go, 1, __ATOMIC_RELAXED );
""")
edit(JIT, """static size_t next_arena_size = FEX_ARENA_FIRST_SIZE;
""", """#include <stdio.h>
static size_t next_arena_size = FEX_ARENA_FIRST_SIZE;
#ifdef __SWITCH2__
extern void wine_nx_runtime_trace( const char *msg );
unsigned int wine_nx_jit_writes, wine_nx_jit_last_size;
unsigned long long wine_nx_jit_last;

static void trace_arena( const char *what, const struct fex_jit_arena *arena, size_t size, unsigned int result )
{
    char text[128];

    snprintf( text, sizeof(text), "[YARG] room for translated code: %s %zu MB at %p, result %#x, %u pieces written",
              what, size >> 20, arena->rx, result, wine_nx_jit_writes );
    wine_nx_runtime_trace( text );
}
#endif
""")
edit(JIT, """            result = create_code_arena( arena, capacity, alignment, &stage );
""", """#ifdef __SWITCH2__
            trace_arena( "making", arena, capacity, 0 );
#endif
            result = create_code_arena( arena, capacity, alignment, &stage );
#ifdef __SWITCH2__
            trace_arena( "made", arena, capacity, result );
#endif
""")
edit(JIT, """        range.size = size;
        (void)offset;
""", """        range.size = size;
        (void)offset;
        wine_nx_jit_writes++;
        wine_nx_jit_last = (uintptr_t)rx;
        wine_nx_jit_last_size = size;
""")
edit(RUNTIME, """static void *log_flusher( void *arg )
{
""", """#ifdef YARG_NX2
static void log_last_moments( void )
{
    extern struct wine_nx_last_call { unsigned int tid, id, inside, calls; } wine_nx_last_calls[256];
    extern unsigned int wine_nx_threads_held, wine_nx_threads_let_go;
    extern unsigned int wine_nx_jit_writes, wine_nx_jit_last_size;
    extern unsigned long long wine_nx_jit_last;
    static unsigned int seen[256];
    static u64 start;
    unsigned int i, shown = 0;
    char line[900];
    int len;
    u64 ms;

    if (!start) start = armGetSystemTick();
    ms = armTicksToNs( armGetSystemTick() - start ) / 1000000;
    if (ms > 300000) return;
    len = snprintf( line, sizeof(line), "[LAST] %llu ms code %u %#llx+%#x held %u let go %u calls",
                    (unsigned long long)ms, wine_nx_jit_writes, wine_nx_jit_last, wine_nx_jit_last_size,
                    wine_nx_threads_held, wine_nx_threads_let_go );
    for (i = 0; i < 256 && shown < 24 && len < (int)sizeof(line) - 40; i++)
    {
        const struct wine_nx_last_call *call = &wine_nx_last_calls[i];
        unsigned int calls = call->calls;

        if (calls == seen[i] && !(i == 1 && calls)) continue;
        len += snprintf( line + len, sizeof(line) - len, " %u:%x%c%u", call->tid, call->id,
                         __atomic_load_n( &call->inside, __ATOMIC_ACQUIRE ) ? '>' : '<', calls - seen[i] );
        seen[i] = calls;
        shown++;
    }
    if (shown) log_line( "%s", line );
}
#endif

static void *log_flusher( void *arg )
{
""")
edit(RUNTIME, """        runtime_alternate_clean();
        pthread_mutex_lock( &log_mutex );
""", """        runtime_alternate_clean();
#ifdef YARG_NX2
        log_last_moments();
#endif
        pthread_mutex_lock( &log_mutex );
""")
# --- Build 23 ---------------------------------------------------------------

# The memory each thread asked for last, and a log named after the build.
edit(SIGNAL, """struct wine_nx_last_call { unsigned int tid, id, inside, calls; } wine_nx_last_calls[256];
""", """struct wine_nx_last_call { unsigned int tid, id, inside, calls; } wine_nx_last_calls[256];
/* The last memory given (0x18), freed (0x1e), protected (0x50) or unmapped (0x2a). */
struct wine_nx_last_memory { unsigned int tid, id, status, kind; unsigned long long addr, size; } wine_nx_last_memory[64];
unsigned int wine_nx_last_memory_count;

static void note_memory( unsigned int tid, unsigned int id, ULONG_PTR status, ULONG_PTR x1, ULONG_PTR x2, ULONG_PTR x3,
                         ULONG_PTR x4 )
{
    struct wine_nx_last_memory *last;

    if (id != 0x18 && id != 0x1e && id != 0x50 && id != 0x2a) return;
    last = &wine_nx_last_memory[__atomic_fetch_add( &wine_nx_last_memory_count, 1, __ATOMIC_RELAXED ) & 63];
    last->tid = tid;
    last->id = id;
    last->status = status;
    last->kind = id == 0x18 ? x4 : id == 0x2a ? 0 : x3;
    last->addr = last->size = 0;
    if (id == 0x2a) last->addr = x1;
    else if (!(unsigned int)status)  /* it wrote both, so they can be read */
    {
        last->addr = *(ULONG_PTR *)x1;
        last->size = *(SIZE_T *)(id == 0x18 ? x3 : x2);
    }
}
""")
edit(SIGNAL, """    __atomic_store_n( &last_call->inside, 0, __ATOMIC_RELEASE );
""", """    __atomic_store_n( &last_call->inside, 0, __ATOMIC_RELEASE );
    note_memory( last_tid, syscall_id, result, x1, x2, x3, x4 );
""")
edit(RUNTIME, """    if (shown) log_line( "%s", line );
""", """    if (shown) log_line( "%s", line );
    {
        extern struct wine_nx_last_memory { unsigned int tid, id, status, kind; unsigned long long addr, size; }
            wine_nx_last_memory[64];
        extern unsigned int wine_nx_last_memory_count;
        static unsigned int told;
        unsigned int count = __atomic_load_n( &wine_nx_last_memory_count, __ATOMIC_RELAXED );

        if (count == told) return;
        len = snprintf( line, sizeof(line), "[LASTMEM] %u:", count - told );
        if (count - told > 12) told = count - 12;
        for (; told != count && len < (int)sizeof(line) - 90; told++)
        {
            const struct wine_nx_last_memory *last = &wine_nx_last_memory[told & 63];

            len += snprintf( line + len, sizeof(line) - len, " %u:%x %#llx+%#llx %#x=%x", last->tid, last->id,
                             last->addr, last->size, last->kind, last->status );
        }
        told = count;
        log_line( "%s", line );
    }
""")
edit(RUNTIME, """    snprintf( path, sizeof(path), "%s/%s%s%s.log", RUNTIME_LOGS, name,
""", """#ifdef YARG_NX2
    if (strlen( name ) + 8 < sizeof(name)) strcat( name, "-37" );
#endif
    snprintf( path, sizeof(path), "%s/%s%s%s.log", RUNTIME_LOGS, name,
""")


# --- Build 24 ---------------------------------------------------------------

# Every run that ended early ended while YARG builds its word list, when the game's
# garbage collector runs most. Hold it off as Unity does for a game that turns it
# off (GC_disable's counter) until memory runs low.
edit(VIRTUAL, """/***********************************************************************
 *             virtual_map_image
 *
""", """#ifdef YARG_NX2
static int *yarg_gc_off;

/* mono-2.0-bdwgc.dll of YARG 0.15.0: GC_dont_gc, zero in the file. */
static void hold_off_gc( char *base, SIZE_T size )
{
    const IMAGE_DOS_HEADER *dos = (const IMAGE_DOS_HEADER *)base;
    const IMAGE_NT_HEADERS64 *nt;

    if (size != 0xa42000 || dos->e_magic != IMAGE_DOS_SIGNATURE || dos->e_lfanew > 0x800) return;
    nt = (const IMAGE_NT_HEADERS64 *)(base + dos->e_lfanew);
    if (nt->Signature != IMAGE_NT_SIGNATURE || nt->FileHeader.Machine != IMAGE_FILE_MACHINE_AMD64 ||
        nt->FileHeader.TimeDateStamp != 0x68ee77be || nt->OptionalHeader.CheckSum != 0x77b4b3) return;
    if (!(get_page_vprot( base + 0x73d264 ) & (VPROT_WRITE | VPROT_WRITECOPY)) || *(int *)(base + 0x73d264))
    {
        if (&wine_nx_runtime_trace) wine_nx_runtime_trace( "[YARG] garbage collection: cannot be held off" );
        return;
    }
    __atomic_add_fetch( (int *)(base + 0x73d264), 1, __ATOMIC_SEQ_CST );
    yarg_gc_off = (int *)(base + 0x73d264);
    if (&wine_nx_runtime_trace) wine_nx_runtime_trace( "[YARG] garbage collection: held off" );
}

/* From the log's thread. Never undone: the game's own switch works as before then. */
void yarg_nx2_watch_memory( unsigned long long free_bytes )
{
    int *off = yarg_gc_off;

    if (!off || free_bytes >= 1536ull << 20) return;
    yarg_gc_off = NULL;
    __atomic_sub_fetch( off, 1, __ATOMIC_SEQ_CST );
    if (&wine_nx_runtime_trace) wine_nx_runtime_trace( "[YARG] garbage collection: on again, memory runs low" );
}
#endif

/***********************************************************************
 *             virtual_map_image
 *
""")
edit(VIRTUAL, """        if (is_builtin && !offset) add_builtin_module( view->base, NULL );
        *addr_ptr = view->base;
""", """        if (is_builtin && !offset) add_builtin_module( view->base, NULL );
#ifdef YARG_NX2
        if (!is_builtin && !offset) hold_off_gc( view->base, size );
#endif
        *addr_ptr = view->base;
""")
edit(RUNTIME, """#ifdef YARG_NX2
        log_last_moments();
#endif
""", """#ifdef YARG_NX2
        {
            extern void yarg_nx2_watch_memory( unsigned long long free_bytes );
            extern size_t wine_nx_native_heap_free_lower_bound(void);
            extern unsigned int yarg_nx2_pauses;
            extern unsigned long long yarg_nx2_fex_heap_bytes;
            static unsigned int rounds;
            /* The kernel counts all of the heap as used from the start. */
            const unsigned long long free_bytes = wine_nx_native_heap_free_lower_bound();

            yarg_nx2_watch_memory( free_bytes );
            if (!(rounds++ % 50))
                log_line( "[YARG] memory: at least %llu MB free, %llu MB for the translator's pieces, threads paused %u times",
                          free_bytes >> 20, __atomic_load_n( &yarg_nx2_fex_heap_bytes, __ATOMIC_RELAXED ) >> 20,
                          __atomic_load_n( &yarg_nx2_pauses, __ATOMIC_RELAXED ) );
        }
        (void)log_last_moments;  /* for a crash: a line each 200 ms */
#endif
""")


# --- Build 25 ---------------------------------------------------------------

# How often the game's garbage collector pauses a thread.
edit(HORIZON, """        if (value && !yarg_nx2_exceptions && !told++)
""", """        if (value) __atomic_add_fetch( &yarg_nx2_pauses, 1, __ATOMIC_RELAXED );
        if (value && !yarg_nx2_exceptions && !told++)
""")
edit(HORIZON, """#ifndef HORIZON_STANDALONE_SYNTAX
static void horizon_server_set_suspend_doorbell_locked(""", """#ifdef YARG_NX2
unsigned int yarg_nx2_pauses;
#endif

#ifndef HORIZON_STANDALONE_SYNTAX
static void horizon_server_set_suspend_doorbell_locked(""")
# The stand-in figures say 0 % busy, so Mono added a thread to its pool every half
# second while one waited: 130 of them, all in each other's way. At 80 % and over it
# waits a second for each thread it has.
edit("dlls/ntdll/unix/system.c", """                sppi[n].KernelTime.QuadPart = 1 * i;
                sppi[n].UserTime.QuadPart   = 2 * i;
                sppi[n].IdleTime.QuadPart   = 3 * i;
""", """#ifdef YARG_NX2
                sppi[n].KernelTime.QuadPart = 1 * i;    /* the idle time is part of it */
                sppi[n].UserTime.QuadPart   = 9 * i;
                sppi[n].IdleTime.QuadPart   = 1 * i;
#else
                sppi[n].KernelTime.QuadPart = 1 * i;
                sppi[n].UserTime.QuadPart   = 2 * i;
                sppi[n].IdleTime.QuadPart   = 3 * i;
#endif
""")
# src/fex_heap.c keeps the translator's memory off newlib's one lock.
edit(UNIX, """    pointer = p->zero ? calloc( 1, p->size ) : malloc( p->size );
""", """#ifdef YARG_NX2
    pointer = yarg_nx2_fex_malloc( p->size, p->zero );
#else
    pointer = p->zero ? calloc( 1, p->size ) : malloc( p->size );
#endif
""")
edit(UNIX, """    pointer = realloc( (void *)(ULONG_PTR)p->pointer, p->size );
""", """#ifdef YARG_NX2
    pointer = yarg_nx2_fex_realloc( (void *)(ULONG_PTR)p->pointer, p->size );
#else
    pointer = realloc( (void *)(ULONG_PTR)p->pointer, p->size );
#endif
""")
edit(UNIX, """    free( (void *)(ULONG_PTR)p->pointer );
""", """#ifdef YARG_NX2
    yarg_nx2_fex_free( (void *)(ULONG_PTR)p->pointer );
#else
    free( (void *)(ULONG_PTR)p->pointer );
#endif
""")
edit(UNIX, """static NTSTATUS heap_allocate( void *args )
""", """#ifdef YARG_NX2
#include "fex_heap.h"
#endif

static NTSTATUS heap_allocate( void *args )
""")


# --- Build 26 ---------------------------------------------------------------

# Code that is let go gets a line that reaches the card before it goes: what runs in it
# after that ends the program without a word.
edit(JIT, """    next = arena->next;
    if (close_arena( arena )) return EIO;
""", """    next = arena->next;
#ifdef __SWITCH2__
    trace_arena( "letting go of", arena, arena->size, 0 );
    svcSleepThread( 400000000 );
#endif
    if (close_arena( arena )) return EIO;
""")


# --- Build 27 ---------------------------------------------------------------

# A map of the translated code, for the address in the console's crash report.
edit(JIT, """        wine_nx_jit_last_size = size;
""", """        wine_nx_jit_last_size = size;
        {
            extern void yarg_nx2_note_code( const void *rx, const void *rw, size_t size, size_t room );
            yarg_nx2_note_code( rx, rw, size, mapping->size - offset );
        }
""")
edit(RUNTIME, """static void stop_log_flusher( void )
{
""", """static void stop_log_flusher( void )
{
#ifdef YARG_NX2
    extern void yarg_nx2_code_map_stop( void );
    yarg_nx2_code_map_stop();
#endif
""")
edit(RUNTIME, """    log_line( "[YARG] YARG-NX2 " YARG_NX2_VERSION ", build " YARG_NX2_BUILD );
""", """    extern void yarg_nx2_code_map_start( const char *path );

    log_line( "[YARG] YARG-NX2 " YARG_NX2_VERSION ", build " YARG_NX2_BUILD );
    yarg_nx2_code_map_start( "/switch/yarg-nx2/logs/YARG-" YARG_NX2_BUILD ".map" );
""")


# --- Build 28 ---------------------------------------------------------------

# Where the busy threads stand before the first screen (src/last_steps.h).
edit(PROFILE, """/* Translated code by module, busiest first. */
""", """#ifdef YARG_NX2
#include "last_steps.h"
#endif

/* Translated code by module, busiest first. */
""")
edit(RUNTIME, """    yarg_nx2_code_map_start( "/switch/yarg-nx2/logs/YARG-" YARG_NX2_BUILD ".map" );
""", """    yarg_nx2_code_map_start( "/switch/yarg-nx2/logs/YARG-" YARG_NX2_BUILD ".map" );
    {
        extern void yarg_nx2_steps_start( const char *path );
        yarg_nx2_steps_start( "/switch/yarg-nx2/logs/YARG-" YARG_NX2_BUILD ".steps" );
    }
""")
edit(RUNTIME, """    wine_nx_compositor_stop();
    wine_nx_profile_stop();
""", """    wine_nx_compositor_stop();
    wine_nx_profile_stop();
#ifdef YARG_NX2
    {
        extern void yarg_nx2_steps_stop( void );
        yarg_nx2_steps_stop();
    }
#endif
""")

# --- Build 30 ---------------------------------------------------------------

# What every thread did last, for a helper that outlives the program (src/last_trace.c).
FEX_UNIX = "horizon-wine/source/fex_unix.c"
edit(FEX_UNIX, """static NTSTATUS attach_thread( void *args )
{
    (void)args;
""", """static NTSTATUS attach_thread( void *args )
{
#ifdef YARG_NX2
    extern void *yarg_nx2_trace_thread( unsigned int tid, void *teb );

    /* Only a FEX built with FEX_TRACE asks for a place; without one, noting a call ends at once. */
    if (args) *(ULONG64 *)args = (ULONG_PTR)yarg_nx2_trace_thread( HandleToULong( NtCurrentTeb()->ClientId.UniqueThread ),
                                                                   NtCurrentTeb() );
#endif
    (void)args;
""")
edit(SIGNAL, """    __atomic_store_n( &last_call->inside, 1, __ATOMIC_RELEASE );
#endif
""", """    __atomic_store_n( &last_call->inside, 1, __ATOMIC_RELEASE );
    unsigned int trace_number = yarg_nx2_trace_enter( 1u << 28 | syscall_id, handler, x1 );
#endif
""")
edit(SIGNAL, """    __atomic_store_n( &last_call->inside, 0, __ATOMIC_RELEASE );
""", """    __atomic_store_n( &last_call->inside, 0, __ATOMIC_RELEASE );
    yarg_nx2_trace_leave( trace_number );
""")
edit(SIGNAL, """static __thread unsigned int wine_nx_syscall_sample;
#ifdef YARG_NX2
""", """static __thread unsigned int wine_nx_syscall_sample;
#ifdef YARG_NX2
extern unsigned int yarg_nx2_trace_enter( unsigned int kind, const void *target, unsigned long long arg );
extern void yarg_nx2_trace_leave( unsigned int number );
""")
edit(SIGNAL, """    status = table[index]( args );
    end_kernel_call( frame, outer );
""", """#ifdef YARG_NX2
    unsigned int trace_number = yarg_nx2_trace_enter( 2u << 28 | (index & 0xfffffff), (void *)table[index], (ULONG_PTR)args );
#endif
    status = table[index]( args );
#ifdef YARG_NX2
    yarg_nx2_trace_leave( trace_number );
#endif
    end_kernel_call( frame, outer );
""")
edit(RUNTIME, """        extern void yarg_nx2_steps_stop( void );
        yarg_nx2_steps_stop();
""", """        extern void yarg_nx2_steps_stop( void );
        extern void yarg_nx2_trace_stop( void );
        yarg_nx2_steps_stop();
        yarg_nx2_trace_stop();
""")


# ---- Vulkan: released records -------------------------------------------
# See src/vk_keep.c: the driver died in vkCmdBeginRenderPass of the second frame.
THUNKS = "dlls/winevulkan/vulkan_thunks.c"
edit(THUNKS, """#include "vulkan_private.h"

WINE_DEFAULT_DEBUG_CHANNEL(vulkan);
""", """#include "vulkan_private.h"
#ifdef __SWITCH2__
#include "../../horizon-wine/source/vk_keep.h"
#else
#define yarg_nx2_keep_made(...) do {} while (0)
#define yarg_nx2_keep_gone(...) do {} while (0)
#define yarg_nx2_keep_begin(...) do {} while (0)
#define yarg_nx2_keep_begun(...) do {} while (0)
#endif

WINE_DEFAULT_DEBUG_CHANNEL(vulkan);
""")
def keep(call, kind, handle=None, parts="NULL", count="0"):
    if handle is None:
        gone = "    yarg_nx2_keep_gone( %s, params->%s );\n" % kind
        edit(THUNKS, call, gone + call)
    else:
        made = "    yarg_nx2_keep_made( %s, params->result ? 0 : *params->%s, %s, %s, params->result );\n" % (kind, handle, parts, count)
        edit(THUNKS, call, call + made)
HOST = "vulkan_device_from_handle(params->device)->"
keep("    params->result = vk_funcs->p_vkCreateImage(params->device, &pCreateInfo_host, params->pAllocator, params->pImage);\n",
     "KEEP_IMAGE", "pImage")
keep(f"    params->result = {HOST}p_vkCreateImageView({HOST}host.device, params->pCreateInfo, NULL, params->pView);\n",
     "KEEP_VIEW", "pView", "&params->pCreateInfo->image", "1")
keep(f"    params->result = {HOST}p_vkCreateFramebuffer({HOST}host.device, params->pCreateInfo, NULL, params->pFramebuffer);\n",
     "KEEP_FRAMEBUFFER", "pFramebuffer", "params->pCreateInfo->pAttachments", "params->pCreateInfo->attachmentCount")
for name in ("vkCreateRenderPass", "vkCreateRenderPass2", "vkCreateRenderPass2KHR"):
    keep(f"    params->result = {HOST}p_{name}({HOST}host.device, params->pCreateInfo, NULL, params->pRenderPass);\n", "KEEP_PASS", "pRenderPass")
for name, kind, what in (("vkDestroyImage", "KEEP_IMAGE", "image"), ("vkDestroyImageView", "KEEP_VIEW", "imageView"),
                         ("vkDestroyFramebuffer", "KEEP_FRAMEBUFFER", "framebuffer"), ("vkDestroyRenderPass", "KEEP_PASS", "renderPass")):
    keep(f"    {HOST}p_{name}({HOST}host.device, params->{what}, NULL);\n", (kind, what))
for name, last in (("vkCmdBeginRenderPass", "contents"), ("vkCmdBeginRenderPass2", "pSubpassBeginInfo"), ("vkCmdBeginRenderPass2KHR", "pSubpassBeginInfo")):
    commands = "vulkan_command_buffer_from_handle(params->commandBuffer)->"
    call = f"    {commands}device->p_{name}({commands}host.command_buffer, params->pRenderPassBegin, params->{last});\n"
    edit(THUNKS, call, f"    yarg_nx2_keep_begin( {commands}host.command_buffer, params->pRenderPassBegin );\n" + call + "    yarg_nx2_keep_begun();\n")
edit("dlls/win32u/vulkan.c", """    if ((res = instance->p_vkCreateDevice( physical_device->host.physical_device, create_info, NULL /* allocator */, &host_device ))) goto failed;
""", """#ifdef __SWITCH2__
    {
        /* The device keeps a copy of these and lets go of everything through them. */
        static const VkAllocationCallbacks keep = { NULL, (PFN_vkAllocationFunction)yarg_nx2_keep_alloc,
            (PFN_vkReallocationFunction)yarg_nx2_keep_realloc, yarg_nx2_keep_free };
        if ((res = instance->p_vkCreateDevice( physical_device->host.physical_device, create_info, &keep, &host_device ))) goto failed;
    }
#else
    if ((res = instance->p_vkCreateDevice( physical_device->host.physical_device, create_info, NULL /* allocator */, &host_device ))) goto failed;
#endif
""")
edit("dlls/win32u/vulkan.c", """    return device->p_vkGetSwapchainImagesKHR( device->host.device, swapchain->obj.host.swapchain, count, images );
}
""", """#ifdef __SWITCH2__
    {
        VkResult res = device->p_vkGetSwapchainImagesKHR( device->host.device, swapchain->obj.host.swapchain, count, images );

        for (i = 0; images && res >= 0 && i < *count; ++i) yarg_nx2_keep_made( KEEP_IMAGE, images[i], NULL, 0, 0 );
        return res;
    }
#endif
    return device->p_vkGetSwapchainImagesKHR( device->host.device, swapchain->obj.host.swapchain, count, images );
}
""")
edit("dlls/win32u/vulkan.c", """#ifdef __SWITCH__
#include "../../horizon-wine/source/osk.h"
""", """#ifdef __SWITCH2__
#include "../../horizon-wine/source/vk_keep.h"
#endif
#ifdef __SWITCH__
#include "../../horizon-wine/source/osk.h"
""")
edit("dlls/win32u/vulkan.c", """    nx_vk_trace( "[NXVK] destroying swapchain %p", swapchain );
""", """    nx_vk_trace( "[NXVK] destroying swapchain %p", swapchain );
    {
        VkImage images[8];
        uint32_t count = ARRAY_SIZE(images);

        if (device->p_vkGetSwapchainImagesKHR( device->host.device, swapchain->obj.host.swapchain, &count, images ) >= 0)
            for (uint32_t i = 0; i < count; ++i) yarg_nx2_keep_gone( KEEP_IMAGE, images[i] );
    }
""")

# --- Build 32 ---------------------------------------------------------------
# YARG ignored the arrows: Wine finds the number pad's 8, 4, 6 and 2 first, which share
# their scan codes, and sent those. Only the extended flag tells them apart.
edit("dlls/win32u/winnx_drv.c", """/* One key, down or up, with a real scan code the way wine_nx_send_key
""", """/* The keys between the letters and the number pad. */
static BOOL wine_nx_extended_vk( UINT vk )
{
    return (vk >= VK_PRIOR && vk <= VK_DOWN) || vk == VK_INSERT || vk == VK_DELETE;
}

/* One key, down or up, with a real scan code the way wine_nx_send_key
""")
edit("dlls/win32u/winnx_drv.c", """static void wine_nx_send_key( const struct input_key_event *event )
{
""", """static BOOL wine_nx_extended_vk( UINT vk );

static void wine_nx_send_key( const struct input_key_event *event )
{
""")
edit("dlls/win32u/winnx_drv.c", "    if ((scan & 0xff00) == 0xe000 || event->code == INPUT_NUMPAD_ENTER) input", "    if ((scan & 0xff00) == 0xe000 || event->code == INPUT_NUMPAD_ENTER || wine_nx_extended_vk( event->code )) input")
edit("dlls/win32u/winnx_drv.c", "    if ((scan & 0xff00) == 0xe000) input.ki", "    if ((scan & 0xff00) == 0xe000 || wine_nx_extended_vk( vk )) input.ki")
# A stick leaning to a side gave two arrows at once.
edit("horizon-wine/source/input_profile.c", """    input_filter_stick( &filtered.axis[2], &filtered.axis[3], profile->deadzone[1] );
    memset( output, 0, sizeof(*output) );
""", """    input_filter_stick( &filtered.axis[2], &filtered.axis[3], profile->deadzone[1] );
#ifdef YARG_NX2
    filtered.axis[abs( filtered.axis[0] ) > abs( filtered.axis[1] ) ? 1 : 0] = 0;
#endif
    memset( output, 0, sizeof(*output) );
""")
# YARG reads the clock some 70,000 times a second. One read in 64 goes the whole way,
# so that the thread still ends or pauses when it should.
edit(SIGNAL, """    const struct kernel_frame *frame = (const struct kernel_frame *)stack_args - 1;
    const struct kernel_frame *outer;
""", """    const struct kernel_frame *frame = (const struct kernel_frame *)stack_args - 1;
    const struct kernel_frame *outer;
#ifdef YARG_NX2
    static __thread unsigned int clock_reads;

    if (syscall_id == 0x31 && x0 && (++clock_reads & 63))
        return NtQueryPerformanceCounter( (LARGE_INTEGER *)x0, (LARGE_INTEGER *)x1 );
#endif
""")
edit(RUNTIME, """    yarg_nx2_code_map_start( "/switch/yarg-nx2/logs/YARG-" YARG_NX2_BUILD ".map" );
""", """    yarg_nx2_code_map_start( "/switch/yarg-nx2/logs/YARG-" YARG_NX2_BUILD ".map" );
    {
        extern int yarg_nx2_fast_settings( const char *settings, const char *done );
        int changed = yarg_nx2_fast_settings( "sdmc:/switch/yarg-nx2/drive_c/users/steamuser/AppData/LocalLow/YARC/YARG/release/settings.json",
                                              "sdmc:/switch/yarg-nx2/config/yarg-fast-settings.txt" );
        log_line( "[YARG] the game's settings for speed: %d", changed );
    }
""")

# --- Build 33 ---------------------------------------------------------------
# The controller for playing (src/pad_play.h), and the arrow only while it is of use.
edit(RUNTIME, """static int wine_nx_cursor_visible = 1;  /* 0 while the program hides the mouse cursor */
""", """static int wine_nx_cursor_visible = 1;  /* 0 while the program hides the mouse cursor */
static int yarg_nx2_arrow;              /* touched lately, or the right stick has the pointer */
static int cursor_drawn(void)
{
    return wine_nx_cursor_visible && __atomic_load_n( &yarg_nx2_arrow, __ATOMIC_RELAXED );
}
""")
edit(RUNTIME, """#include "pointer_cursor.h"
""", """#include "pointer_cursor.h"
#include "pad_play.h"
""")
edit(RUNTIME, "        visible = wine_nx_cursor_visible;\n", "        visible = cursor_drawn();\n")
edit(RUNTIME, """            if (wine_nx_cursor_visible)
                pointer_cursor_paint( &wine_nx_cursor, wine_nx_fb_pending_bits, wine_nx_fb_pending_stride, 1 );
            framebufferEnd( &wine_nx_fb );
            if (wine_nx_cursor_visible)
""", """            const int drawn = cursor_drawn();

            if (drawn)
                pointer_cursor_paint( &wine_nx_cursor, wine_nx_fb_pending_bits, wine_nx_fb_pending_stride, 1 );
            framebufferEnd( &wine_nx_fb );
            if (drawn)
""")
edit(RUNTIME, "        if (wine_nx_cursor_visible) wine_nx_cursor_moved = 1;\n", "        if (cursor_drawn()) wine_nx_cursor_moved = 1;\n")
edit(RUNTIME, "    int visible = wine_nx_cursor_visible;\n", "    int visible = cursor_drawn();\n")
edit(RUNTIME, "    int x = (int)wine_nx_cursor.x, y = (int)wine_nx_cursor.y;\n", "    int x = (int)wine_nx_cursor.x, y = (int)wine_nx_cursor.y;\n    visible = cursor_drawn();\n")
edit(RUNTIME, "    visible = wine_nx_cursor_visible;\n    pthread_mutex_unlock( &wine_nx_fb_mutex );\n    return visible;\n",
              "    visible = cursor_drawn();\n    pthread_mutex_unlock( &wine_nx_fb_mutex );\n    return visible;\n")
# The right stick is shaken while star power, on -, is pressed.
edit(RUNTIME, "        const u64 osk = HidNpadButton_Minus | HidNpadButton_StickR;\n", "        const u64 osk = HidNpadButton_Minus | HidNpadButton_StickL;\n")
edit(RUNTIME, """    emulate = !keyboard && profile->mode == INPUT_KEYBOARD_MOUSE;
""", """    emulate = !keyboard && profile->mode == INPUT_KEYBOARD_MOUSE;
    static struct pad_play play;
    pad_play_pointer( &play, raw.buttons, armTicksToNs( now ) );
""")
edit(RUNTIME, "        input_map_keys( profile, &raw, &mapped );\n", "        pad_play_map( &play, profile, &raw, &mapped, armTicksToNs( now ) );\n")
edit(RUNTIME, """    if (leave) wine_nx_request_quit( "+ and - held" );
""", """    if (leave) wine_nx_request_quit( "+ and - held" );
    {
        const int arrow = pad_play_arrow( &play, touching, armTicksToNs( now ) );

        if (__atomic_exchange_n( &yarg_nx2_arrow, arrow, __ATOMIC_RELAXED ) != arrow)
        {
            pthread_mutex_lock( &wine_nx_fb_mutex );
            wine_nx_cursor_moved = 1;  /* present the change */
            pthread_mutex_unlock( &wine_nx_fb_mutex );
        }
    }
""")
edit(RUNTIME, """        log_line( "[YARG] the game's settings for speed: %d", changed );
""", """        log_line( "[YARG] the game's settings for speed: %d", changed );
        extern int yarg_nx2_light_background( const char *settings, const char *done );
        yarg_nx2_light_background( "sdmc:/switch/yarg-nx2/drive_c/users/steamuser/AppData/LocalLow/YARC/YARG/release/settings.json",
                                   "sdmc:/switch/yarg-nx2/config/yarg-light-background.txt" );
        extern int yarg_nx2_no_echo( const char *settings, const char *done );
        yarg_nx2_no_echo( "sdmc:/switch/yarg-nx2/drive_c/users/steamuser/AppData/LocalLow/YARC/YARG/release/settings.json",
                          "sdmc:/switch/yarg-nx2/config/yarg-no-echo.txt" );
        extern int yarg_nx2_no_whammy_sound( const char *settings, const char *done );
        yarg_nx2_no_whammy_sound( "sdmc:/switch/yarg-nx2/drive_c/users/steamuser/AppData/LocalLow/YARC/YARG/release/settings.json",
                                  "sdmc:/switch/yarg-nx2/config/yarg-no-whammy-sound.txt" );
        extern int yarg_nx2_auto_strum( const char *profiles, const char *done );
        changed = yarg_nx2_auto_strum( "sdmc:/switch/yarg-nx2/drive_c/users/steamuser/AppData/LocalLow/YARC/YARG/release/profiles/profiles.json",
                                       "sdmc:/switch/yarg-nx2/config/yarg-auto-strum.txt" );
        log_line( "[YARG] players given automatic strum: %d", changed );
""")


# --- Build 34 ---------------------------------------------------------------

# The microphone (src/nx_mic.h): recording streams take its functions, the rest the old ones.
edit(AUDIO, """const unixlib_entry_t wine_nx_audio_unix_funcs[] =
{
    nx_process_attach, nx_process_detach, nx_process_attach, nx_process_attach, nx_get_endpoint_ids,
    nx_create_stream, nx_release_stream, nx_start, nx_stop, nx_reset,
    nx_get_render_buffer, nx_release_render_buffer, nx_get_capture_buffer,
    nx_release_capture_buffer, nx_is_format_supported, nx_keep_result,
    nx_get_mix_format, nx_get_device_period, nx_get_buffer_size, nx_get_latency,
    nx_get_current_padding, nx_get_next_packet_size, nx_get_frequency, nx_get_position,
    nx_set_volumes, nx_set_event_handle, nx_keep_result, nx_test_connect, nx_is_started,
""", """#include "nx_mic.h"

const unixlib_entry_t wine_nx_audio_unix_funcs[] =
{
    nx_process_attach, nx_process_detach, nx_process_attach, nx_process_attach, nx2_get_endpoint_ids,
    nx2_create_stream, nx2_release_stream, nx2_start, nx2_stop, nx2_reset,
    nx_get_render_buffer, nx_release_render_buffer, nx2_get_capture_buffer,
    nx2_release_capture_buffer, nx2_is_format_supported, nx_keep_result,
    nx2_get_mix_format, nx_get_device_period, nx2_get_buffer_size, nx2_get_latency,
    nx2_get_current_padding, nx2_get_next_packet_size, nx2_get_frequency, nx2_get_position,
    nx2_set_volumes, nx2_set_event_handle, nx_keep_result, nx_test_connect, nx2_is_started,
""")
edit(AUDIO, "#include <stdlib.h>\n", "#include <stdio.h>\n#include <stdlib.h>\n")

# The keyboard for a text field. Unity draws its fields itself, but gives its window an input
# context while one is selected, and takes it away after; it looks at each message, so one is
# sent now and then.
edit("dlls/win32u/imm.c", """UINT WINAPI NtUserAssociateInputContext( HWND hwnd, HIMC ctx, ULONG flags )
{
    WND *win;
    UINT ret = AICR_OK;
""", """extern void yarg_nx2_text_field( int selected ) __attribute__((weak));

UINT WINAPI NtUserAssociateInputContext( HWND hwnd, HIMC ctx, ULONG flags )
{
    WND *win;
    UINT ret = AICR_OK;
    int selected = -1;
""")
edit("dlls/win32u/imm.c", """        if (win->imc != ctx && get_focus() == hwnd) ret = AICR_FOCUS_CHANGED;
        win->imc = ctx;
    }

    release_win_ptr( win );
""", """        if (win->imc != ctx && get_focus() == hwnd) ret = AICR_FOCUS_CHANGED;
        if (!win->imc != !ctx) selected = ctx != 0;
        win->imc = ctx;
    }

    release_win_ptr( win );
    if (selected >= 0 && &yarg_nx2_text_field) yarg_nx2_text_field( selected );
""")
edit("dlls/win32u/winnx_drv.c", """    keys |= wine_nx_send_keyboard_keys();
    wine_nx_update_cursor();
""", """    keys |= wine_nx_send_keyboard_keys();
    while (yarg_nx2_send_typed()) keys = TRUE;
    if (&wine_nx_osk_clock)
    {
        static unsigned long long woken;
        const unsigned long long now = wine_nx_osk_clock();
        HWND window;

        if (now - woken > 200000000ull && (window = NtUserGetForegroundWindow()))
        {
            woken = now;
            NtUserPostMessage( window, WM_NULL, 0, 0 );
        }
    }
    wine_nx_update_cursor();
""")
edit("dlls/win32u/winnx_drv.c", """/* Whether to draw the arrow, from the cursor the program set and its show
""", """/* Types what the console's own keyboard gave (horizon-wine/source/nx_keyboard.c). */
extern unsigned int yarg_nx2_keyboard_next( unsigned long long now_ns ) __attribute__((weak));

static BOOL yarg_nx2_send_typed(void)
{
    BOOL shift, ctrl = FALSE;
    unsigned int c;
    HKL layout;
    WORD key;

    if (!&yarg_nx2_keyboard_next || !&wine_nx_osk_clock) return FALSE;
    if (!(c = yarg_nx2_keyboard_next( wine_nx_osk_clock() ))) return FALSE;
    layout = NtUserGetKeyboardLayout( 0 );
    if (c == 1) { key = 'A'; ctrl = TRUE; }
    else if (c == 8 || c == 13) key = c;
    else key = NtUserVkKeyScanEx( c, layout );
    if (key == 0xffff || (key & 0x600))  /* no such key: the character itself */
    {
        INPUT input = {0};

        input.type = INPUT_KEYBOARD;
        input.ki.wScan = c;
        input.ki.dwFlags = KEYEVENTF_UNICODE;
        NtUserSendHardwareInput( 0, 0, &input, 0 );
        input.ki.dwFlags |= KEYEVENTF_KEYUP;
        NtUserSendHardwareInput( 0, 0, &input, 0 );
        return TRUE;
    }
    shift = (key & 0x100) != 0;
    if (ctrl) wine_nx_send_vk( layout, VK_CONTROL, FALSE );
    if (shift) wine_nx_send_vk( layout, VK_SHIFT, FALSE );
    wine_nx_send_vk( layout, key & 0xff, FALSE );
    wine_nx_send_vk( layout, key & 0xff, TRUE );
    if (shift) wine_nx_send_vk( layout, VK_SHIFT, TRUE );
    if (ctrl) wine_nx_send_vk( layout, VK_CONTROL, TRUE );
    return TRUE;
}

/* Whether to draw the arrow, from the cursor the program set and its show
""")
edit("horizon-wine/source/osk.h", """void wine_nx_osk_show( int show, unsigned int held );
""", """void wine_nx_osk_show( int show, unsigned int held );
/* Presses a key as if it were on the keyboard, shown or not. */
void wine_nx_osk_tap( unsigned short vk, uint64_t now_ns );
""")
edit("horizon-wine/source/osk.c", """int wine_nx_osk_input( unsigned int held, int stick_x, int stick_y, int touching, int touch_x, int touch_y,
                       uint64_t now_ns )
{
""", """void wine_nx_osk_tap( unsigned short vk, uint64_t now_ns )
{
    pthread_mutex_lock( &osk_lock );
    input_now = now_ns;
    tap( vk );
    pthread_mutex_unlock( &osk_lock );
}

int wine_nx_osk_input( unsigned int held, int stick_x, int stick_y, int touching, int touch_x, int touch_y,
                       uint64_t now_ns )
{
""")
edit(RUNTIME, """#define WINE_NX_POINTER_LEFT  0x1
""", """#ifdef YARG_NX2
/* The keyboard follows the program's text field: up when one is selected, away with it. */
static int text_field, text_keyboard;

/* When the console's own keyboard (nx_keyboard.c) cannot be used. */
void yarg_nx2_floating_keyboard( void )
{
    if (!__atomic_load_n( &text_field, __ATOMIC_RELAXED )) return;
    wine_nx_keyboard_open();
    __atomic_store_n( &text_keyboard, 1, __ATOMIC_RELAXED );
}

void yarg_nx2_text_field( int selected )
{
    if (__atomic_exchange_n( &text_field, selected, __ATOMIC_RELAXED ) == selected) return;
    if (selected && wine_nx_swkbd_auto_enabled)
    {
        extern int yarg_nx2_keyboard_start( void );
        if (!yarg_nx2_keyboard_start()) yarg_nx2_floating_keyboard();
    }
    else if (!selected && __atomic_exchange_n( &text_keyboard, 0, __ATOMIC_RELAXED )) wine_nx_osk_show( 0, 0 );
}

/* Put away by the player: Enter, or the field would keep the controller from the menu. */
static void text_keyboard_poll( void )
{
    if (wine_nx_osk_visible() || !__atomic_exchange_n( &text_keyboard, 0, __ATOMIC_RELAXED )) return;
    if (__atomic_load_n( &text_field, __ATOMIC_RELAXED )) wine_nx_osk_tap( 0x0d, wine_nx_osk_clock() );
}
#else
static void text_keyboard_poll( void ) {}
#endif

#define WINE_NX_POINTER_LEFT  0x1
""")
edit(RUNTIME, """        else swallowed &= held;
        __atomic_store_n( &wine_nx_input_swallowed, swallowed, __ATOMIC_RELAXED );
""", """        else swallowed &= held;
        text_keyboard_poll();
#ifdef YARG_NX2
        {
            extern int yarg_nx2_keyboard_busy( uint64_t now );
            if (yarg_nx2_keyboard_busy( armTicksToNs( now ) ))
            {
                keyboard = on_keyboard = 1;
                swallowed = held;
            }
        }
#endif
        __atomic_store_n( &wine_nx_input_swallowed, swallowed, __ATOMIC_RELAXED );
""")


# What a picture waits for, in a line every ten seconds.
edit("dlls/win32u/vulkan.c", """#include "../../horizon-wine/source/osk.h"
""", """#include "../../horizon-wine/source/osk.h"
#define FRAME_TIMES_HERE
#include "../../horizon-wine/source/frame_times.h"
""")
edit("dlls/win32u/vulkan.c", """    res = device->p_vkAcquireNextImage2KHR( device->host.device, &acquire_info_host, image_index );
""", """    const uint64_t acquire_start = frame_now();
    res = device->p_vkAcquireNextImage2KHR( device->host.device, &acquire_info_host, image_index );
    frame_waited( WAIT_ACQUIRE, acquire_start );
""")
edit("dlls/win32u/vulkan.c", """    res = device->p_vkAcquireNextImageKHR( device->host.device, swapchain->obj.host.swapchain, timeout,
                                              semaphore ? semaphore->host.semaphore : 0, fence ? fence->host.fence : 0,
                                              image_index );
""", """    const uint64_t acquire_start = frame_now();
    res = device->p_vkAcquireNextImageKHR( device->host.device, swapchain->obj.host.swapchain, timeout,
                                              semaphore ? semaphore->host.semaphore : 0, fence ? fence->host.fence : 0,
                                              image_index );
    frame_waited( WAIT_ACQUIRE, acquire_start );
""")
edit("dlls/win32u/vulkan.c", """    res = device->p_vkQueuePresentKHR( queue->host.queue, present_info );
""", """    {
        const uint64_t present_start = frame_now();
        res = device->p_vkQueuePresentKHR( queue->host.queue, present_info );
        frame_waited( WAIT_PRESENT, present_start );
        frame_shown( &yarg_nx2_frame_times, frame_now() );
    }
""")
edit("dlls/winevulkan/vulkan_thunks.c", """#include "vulkan_private.h"
""", """#include "vulkan_private.h"
#include "../../horizon-wine/source/frame_times.h"
""")
edit("dlls/winevulkan/vulkan_thunks.c", """    params->result = vulkan_device_from_handle(params->device)->p_vkWaitForFences(vulkan_device_from_handle(params->device)->host.device, params->fenceCount, pFences_host, params->waitAll, params->timeout);
""", """    const uint64_t wait_start = frame_now();
    params->result = vulkan_device_from_handle(params->device)->p_vkWaitForFences(vulkan_device_from_handle(params->device)->host.device, params->fenceCount, pFences_host, params->waitAll, params->timeout);
    frame_waited( WAIT_GPU, wait_start );
""")
edit(RUNTIME, """                          open_files, most_files );
""", """                          open_files, most_files );
                if (&yarg_nx2_frame_times)
                {
                    char line[320];
                    if (frame_line( &yarg_nx2_frame_times, line, sizeof(line) )) log_line( "%s", line );
                }
""")
edit(RUNTIME, """static void stall_watch( void *arg )
{
""", """#include "frame_times.h"
static void stall_watch( void *arg )
{
""")


# --- Release 0.1 ------------------------------------------------------------
# The folder on the card is switch/yarg-nx2. Autorun's own is switch/wine, which stays in the
# addresses of its repositories and in its update archives (horizon_dlls.[ch], game_fixes.h,
# autorun_install.c): those name a place in Autorun's files, not on the card.
FOLDER = re.compile(r"switch(/|\\\\)wine(?![\w-])")
RENAMED = {
    "dlls/ntdll/unix/horizon.c": 2,
    "dlls/ntdll/unix/horizon_runtime_paths.h": 2,
    "dlls/ntdll/unix/loader.c": 4,
    "horizon-wine/source/forwarder_launch.h": 1,
    "horizon-wine/source/launcher.c": 1,
    "horizon-wine/source/launcher_console.c": 1,
    "horizon-wine/source/launcher_list.h": 2,
    "horizon-wine/source/lsfg.cpp": 3,
    RUNTIME: None,  # counted below: the edits above are in it too
}
edit("horizon-wine/source/autorun_install.c", "open switch/wine/updates/previous.nro", "open switch/yarg-nx2/updates/previous.nro")

# The folder that this was built in stays out of the program.
edit(CMAKE, """find_program(NACPTOOL nacptool HINTS""", """if(YARG_NX2)
    get_filename_component(yarg_nx2_tree "${CMAKE_CURRENT_SOURCE_DIR}/.." ABSOLUTE)
    set_property(SOURCE ../dlls/ntdll/loader.c APPEND PROPERTY COMPILE_OPTIONS "-fmacro-prefix-map=${yarg_nx2_tree}=autorun")
endif()

find_program(NACPTOOL nacptool HINTS""")
edit("horizon-wine/cmake/Media.cmake", """-fdata-sections -D__SWITCH__ -I${LIBNX}/include"
""", """-fdata-sections -D__SWITCH__ -I${LIBNX}/include -fmacro-prefix-map=${yarg_nx2_ffmpeg}=ffmpeg"
""")
edit("horizon-wine/cmake/Media.cmake", """set(media_jobs "$ENV{WINE_NX_JOBS}")
""", """get_filename_component(yarg_nx2_ffmpeg "${WINE_NX_FFMPEG_SOURCE}" ABSOLUTE)
set(media_jobs "$ENV{WINE_NX_JOBS}")
""")


def main():
    if sys.argv[1:] == ["--files"]:
        print(*sorted({path for path, _, _ in EDITS} | set(RENAMED)), sep="\n")
        return
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    root = pathlib.Path(sys.argv[1])
    texts = {}
    for path, old, new in EDITS:
        text = texts.get(path)
        if text is None:
            text = (root / path).read_bytes().decode()
        if text.count(old) != 1:
            sys.exit(f"{path}: found {text.count(old)} times, expected once:\n{old[:200]}")
        texts[path] = text.replace(old, new)
    for path, count in RENAMED.items():
        text = texts[path] if path in texts else (root / path).read_bytes().decode()
        text, found = FOLDER.subn(lambda m: f"switch{m[1]}yarg-nx2", text)
        if found != count and count is not None or not found:
            sys.exit(f"{path}: names the card's folder {found} times, expected {count}")
        texts[path] = text
    for path, text in texts.items():
        (root / path).write_bytes(text.encode())
    for name in ("horizon_romap.h", "horizon_ro.h"):
        shutil.copyfile(HERE / "src" / name, root / "dlls/ntdll/unix" / name)
    for name in ("gpu_trace.c", "open_files.c", "fex_heap.c", "fex_heap.h", "code_map.c", "code_map.h", "last_steps.h", "last_trace.c", "last_trace.h", "vk_keep.c", "vk_keep.h", "yarg_settings.c", "pad_play.h", "cpu_boost.h", "nx_mic.h", "nx_keyboard.c", "frame_times.h"):
        shutil.copyfile(HERE / "src" / name, root / "horizon-wine/source" / name)
    print(f"{len(EDITS)} edits in {len(texts)} files")


if __name__ == "__main__":
    main()
