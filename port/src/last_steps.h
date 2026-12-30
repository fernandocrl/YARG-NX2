/* The console's faster CPU while the program loads its first screen, and from then on where its
 * main thread stands, a hundred times a second: what the time of a picture goes to.
 * Part of thread_profile.c. Read with port/read-steps.py. */
#define STEPS_FILE_SIZE (32 * 1024 * 1024)  /* written round and round */
#define STEPS_BUFFER    (128 * 1024)
#include <unistd.h>
#include "cpu_boost.h"
#define BOOST_UNWANTED  "sdmc:/switch/yarg-nx2/config/yarg-no-boost.txt"  /* a file to leave the speeds alone while playing */
#define STEPS_WANTED    "sdmc:/switch/yarg-nx2/config/yarg-profile.txt"  /* a file to record: it costs some speed */
#define STEPS_THREAD    4  /* the program's first */

struct step
{
    uint32_t mark, tid, kind, holds;  /* holds: see yarg_nx2_hold_threads */
    uint64_t number, tick;
    uint64_t regs[31], sp, pc, psr;  /* x0 to x30 */
    uint64_t callers[16];            /* along the frame pointers */
    uint8_t code[64], stack[1024];   /* from pc - 32, from sp */
    uint8_t guest[512];              /* from x23, the program's own stack pointer in translated code */
};
#define STEP_MARK 0x32504553u

/* The other threads stopped while pages that they may use are away. */
static Handle held[NX_PROF_MAX_THREADS];
static unsigned int held_count, holds, holds_told;
static struct { uintptr_t addr, record; size_t size, record_size; unsigned int threads, us; uint64_t start; } last_hold;

/* Until yarg_nx2_release_threads the caller must not allocate, lock or log. The
 * two locks also keep the sampler from letting a held thread run, and from
 * reading the pages. A thread that Wine already paused stays its own. */
void yarg_nx2_hold_threads( uintptr_t addr, size_t size, uintptr_t record, size_t record_size )
{
    Handle self = threadGetCurHandle();
    unsigned int i;

    pthread_mutex_lock( &profile_mutex );
    pthread_mutex_lock( &registry_mutex );
    last_hold.start = armGetSystemTick();
    last_hold.addr = addr;
    last_hold.size = size;
    last_hold.record = record;
    last_hold.record_size = record_size;
    held_count = 0;
    for (i = 0; i < NX_PROF_MAX_THREADS; i++)
        if (registry[i].handle && registry[i].handle != self &&
            R_SUCCEEDED( svcSetThreadActivity( registry[i].handle, ThreadActivity_Paused ) ))
            held[held_count++] = registry[i].handle;
    __atomic_add_fetch( &holds, 1, __ATOMIC_RELAXED );
}

void yarg_nx2_release_threads(void)
{
    unsigned int i;

    for (i = 0; i < held_count; i++) svcSetThreadActivity( held[i], ThreadActivity_Runnable );
    last_hold.threads = held_count;
    last_hold.us = armTicksToNs( armGetSystemTick() - last_hold.start ) / 1000;
    pthread_mutex_unlock( &registry_mutex );
    pthread_mutex_unlock( &profile_mutex );
}

/* With the threads running again. */
void yarg_nx2_report_hold(void)
{
    unsigned int count = __atomic_load_n( &holds, __ATOMIC_RELAXED );
    char line[200];

    if (count == __atomic_load_n( &holds_told, __ATOMIC_RELAXED ) || count > 40) return;
    __atomic_store_n( &holds_told, count, __ATOMIC_RELAXED );
    snprintf( line, sizeof(line), "[HOLD] %u: %#lx+%#lx of %#lx+%#lx, %u threads for %u us", count,
              (unsigned long)last_hold.addr, (unsigned long)last_hold.size, (unsigned long)last_hold.record,
              (unsigned long)last_hold.record_size, last_hold.threads, last_hold.us );
    wine_nx_runtime_trace( line );
}

static Thread steps_thread;
static int steps_running;
static unsigned char steps_buffer[STEPS_BUFFER] __attribute__((aligned(4096)));

/* As much of it as can be read; the thread is paused, so this neither locks nor allocates. */
static void step_copy( void *to, uint64_t from, size_t size )
{
    MemoryInfo info;

    while (size && readable( from, &info ))
    {
        uint64_t part = info.addr + info.size - from;

        if (part > size) part = size;
        memcpy( to, (const void *)(uintptr_t)from, part );
        to = (char *)to + part;
        from += part;
        size -= part;
    }
}

static int step_read( Handle handle, unsigned int tid, char kind, uint64_t number, struct step *step )
{
    ThreadContext ctx;
    uint64_t frame;
    Result rc;
    int i;

    memset( step, 0, sizeof(*step) );
    if (R_FAILED( svcSetThreadActivity( handle, ThreadActivity_Paused ) )) return 0;
    if (R_SUCCEEDED( rc = svcGetThreadContext3( &ctx, handle ) ))
    {
        step_copy( step->code, ctx.pc.x - 32, sizeof(step->code) );
        step_copy( step->stack, ctx.sp, sizeof(step->stack) );
        step_copy( step->guest, ctx.cpu_gprs[23].x, sizeof(step->guest) );
        for (frame = ctx.fp, i = 0; frame && !(frame & 7) && i < 16; i++)
        {
            uint64_t words[2] = { 0, 0 };

            step_copy( words, frame, sizeof(words) );
            step->callers[i] = words[1];
            if (words[0] <= frame) break;
            frame = words[0];
        }
    }
    svcSetThreadActivity( handle, ThreadActivity_Runnable );
    if (R_FAILED( rc )) return 0;
    step->mark = STEP_MARK;
    step->tid = tid;
    step->kind = kind;
    step->holds = __atomic_load_n( &holds, __ATOMIC_RELAXED );
    step->number = number;
    step->tick = armGetSystemTick();
    for (i = 0; i < 29; i++) step->regs[i] = ctx.cpu_gprs[i].x;
    step->regs[29] = ctx.fp;
    step->regs[30] = ctx.lr;
    step->sp = ctx.sp;
    step->pc = ctx.pc.x;
    step->psr = ctx.psr;
    return 1;
}

/* One round over the threads that ran since the last; the bytes put into the buffer. */
static size_t steps_round( uint64_t *number, size_t used )
{
    static uint64_t ticks[NX_PROF_MAX_THREADS];
    Handle self = threadGetCurHandle();
    unsigned int i;

    for (i = 0; i < NX_PROF_MAX_THREADS && used + sizeof(struct step) <= STEPS_BUFFER; i++)
    {
        Handle handle = registry[i].handle;
        uint64_t now;

        if (!handle || handle == self || registry[i].tid != STEPS_THREAD) continue;
        now = thread_ticks( handle );
        if (now == ticks[i]) continue;
        ticks[i] = now;
        pthread_mutex_lock( &profile_mutex );
        if (step_read( handle, registry[i].tid, registry[i].kind, *number, (struct step *)(steps_buffer + used) ))
        {
            used += sizeof(struct step);
            ++*number;
        }
        pthread_mutex_unlock( &profile_mutex );
    }
    return used;
}

static void steps_say( const char *what, Result rc )
{
    char line[120];

    snprintf( line, sizeof(line), "[YARG] %s: %#x", what, rc );
    wine_nx_runtime_trace( line );
}

/* An application's request for the faster CPU ends only when it is cancelled; asking for the
 * normal mode leaves it, and the graphics chip at its slowest. */
static Result steps_fast( int fast )
{
    return fast ? appletSetCpuBoostMode( ApmCpuBoostMode_FastLoad ) : appletCancelCpuBoostMode();
}

/* The faster CPU to load, the usual speeds to play. */
static void steps_boost( void )
{
    extern unsigned int wine_nx_vk_presents __attribute__((weak));
    struct cpu_boost boost = {0};
    unsigned int lines = 0;
    int on = 1;

    if (!&wine_nx_vk_presents) return;
    while (__atomic_load_n( &steps_running, __ATOMIC_RELAXED ))
    {
        const int want = boost_step( &boost, __atomic_load_n( &wine_nx_vk_presents, __ATOMIC_RELAXED ),
                                     armTicksToNs( armGetSystemTick() ) );

        if (want != on)
        {
            Result rc = steps_fast( want );

            on = want;
            if (lines++ < 100) steps_say( want ? "[BOOST] faster CPU to load" : "[BOOST] usual speeds", rc );
            if (R_FAILED( rc )) break;
        }
        svcSleepThread( 50000000 );
    }
    if (on) steps_fast( 0 );
}

static void steps_main( void *path )
{
    extern unsigned int wine_nx_vk_presents __attribute__((weak));
    const s64 whole = STEPS_FILE_SIZE - STEPS_FILE_SIZE % sizeof(struct step);
    FsFileSystem *card = fsdevGetDeviceFileSystem( "sdmc" );
    uint64_t number = 0;
    size_t used = 0;
    FsFile file;
    s64 at = 0;
    Result rc;

    /* The GPU runs at its slowest meanwhile, so only until there is something to draw. */
    rc = steps_fast( 1 );
    steps_say( "faster CPU while the game loads", rc );
    while (__atomic_load_n( &steps_running, __ATOMIC_RELAXED ) &&
           !(&wine_nx_vk_presents && __atomic_load_n( &wine_nx_vk_presents, __ATOMIC_RELAXED ) >= 60))
        svcSleepThread( 50000000 );
    if (access( STEPS_WANTED, F_OK ) && access( BOOST_UNWANTED, F_OK )) { steps_boost(); return; }
    rc = steps_fast( 0 );
    steps_say( "back to the usual speeds", rc );
    if (!__atomic_load_n( &steps_running, __ATOMIC_RELAXED ) || access( STEPS_WANTED, F_OK )) return;
    fsFsDeleteFile( card, path );
    if (R_FAILED( rc = fsFsCreateFile( card, path, STEPS_FILE_SIZE, 0 ) ) ||
        R_FAILED( rc = fsFsOpenFile( card, path, FsOpenMode_Write, &file ) ))
    {
        wine_nx_runtime_trace( "[YARG] no file for the last steps" );
        return;
    }
    wine_nx_runtime_trace( "[YARG] noting what the main thread does" );
    while (R_SUCCEEDED( rc ))
    {
        const int more = __atomic_load_n( &steps_running, __ATOMIC_RELAXED );
        size_t done = 0;

        if (more)
        {
            used = steps_round( &number, used );
            svcSleepThread( 10000000 );
            if (used + sizeof(struct step) <= STEPS_BUFFER) continue;
        }
        while (done < used && R_SUCCEEDED( rc ))
        {
            size_t part = used - done;

            if ((s64)part > whole - at) part = whole - at;
            rc = fsFileWrite( &file, at, steps_buffer + done, part, FsWriteOption_None );
            done += part;
            if ((at += part) == whole) at = 0;
        }
        used = 0;
        if (!more) break;
    }
    fsFileClose( &file );
    if (R_FAILED( rc )) steps_say( "the main thread's steps cannot be written", rc );
}

void yarg_nx2_steps_start( const char *path )
{
    static char name[FS_MAX_PATH] __attribute__((aligned(8)));

    if (steps_running) return;
    if (!envIsSyscallHinted( 0x32 ) || !envIsSyscallHinted( 0x33 )) return;
    strncpy( name, path, sizeof(name) - 1 );
    steps_running = 1;
    if (R_FAILED( threadCreate( &steps_thread, steps_main, name, NULL, 0x8000, 0x24, -2 ) )) steps_running = 0;
    else if (R_FAILED( threadStart( &steps_thread ) )) { steps_running = 0; threadClose( &steps_thread ); }
    if (!steps_running) wine_nx_runtime_trace( "[YARG] no thread for the last steps" );
}

void yarg_nx2_steps_stop( void )
{
    if (!steps_running) return;
    __atomic_store_n( &steps_running, 0, __ATOMIC_RELAXED );
    if (R_SUCCEEDED( waitSingle( waiterForThread( &steps_thread ), 3000000000ULL ) )) threadClose( &steps_thread );
}
