#include "last_trace.h"
#include <stdio.h>
#include <string.h>
#ifdef __SWITCH__
#include <switch.h>
/* kaihen.h uses C11's static_assert; Autorun is built as gnu99. */
#ifndef static_assert
#define static_assert _Static_assert
#endif
#include <kaihen.h>
#endif

struct trace yarg_nx2_trace __attribute__((aligned(4096)));
static __thread struct trace_thread *self;

static uint64_t tick(void)
{
    uint64_t value;
    __asm__ volatile( "mrs %0, cntpct_el0" : "=r"(value) );
    return value;
}

/* A place for the calling thread; FEX's JIT writes there too. Threads past the last share it. */
void *yarg_nx2_trace_thread( unsigned int tid, void *teb )
{
    if (!self)
    {
        unsigned int i = __atomic_fetch_add( &yarg_nx2_trace.threads, 1, __ATOMIC_RELAXED );

        self = &yarg_nx2_trace.thread[i < TRACE_THREADS ? i : TRACE_THREADS - 1];
        self->tid = tid;
        self->teb = (uintptr_t)teb;
    }
    return self;
}

unsigned int yarg_nx2_trace_tid( void )
{
    return self ? self->tid : 0;
}

unsigned int yarg_nx2_trace_enter( unsigned int kind, const void *target, unsigned long long arg )
{
    struct trace_thread *thread = self;
    struct trace_call *call;

    if (!thread) return 0;
    call = &thread->call[thread->calls % TRACE_CALLS];
    call->kind = kind;
    call->ticks = TRACE_INSIDE;
    call->target = (uintptr_t)target;
    call->arg = arg;
    call->tick = tick();
    __atomic_store_n( &thread->calls, thread->calls + 1, __ATOMIC_RELEASE );
    return thread->calls;
}

void yarg_nx2_trace_leave( unsigned int number )
{
    struct trace_thread *thread = self;
    struct trace_call *call;
    uint64_t took;

    /* Calls inside this one may have taken its place. */
    if (!thread || !number || thread->calls - number >= TRACE_CALLS) return;
    call = &thread->call[(number - 1) % TRACE_CALLS];
    took = tick() - call->tick;
    call->ticks = took < TRACE_INSIDE ? took : TRACE_INSIDE - 1;
}

/* Called with the lock of code_map.c held. */
void yarg_nx2_trace_code( const void *host, unsigned int size, unsigned long long rip, unsigned int guest )
{
    struct trace_code *code = &yarg_nx2_trace.code[yarg_nx2_trace.codes % TRACE_CODES];

    code->host = (uintptr_t)host;
    code->size = size;
    code->rip = rip;
    code->guest = guest;
    memcpy( code->bytes, (const void *)(uintptr_t)rip, guest < sizeof(code->bytes) ? guest : sizeof(code->bytes) );
    __atomic_store_n( &yarg_nx2_trace.codes, yarg_nx2_trace.codes + 1, __ATOMIC_RELEASE );
}

#ifdef __SWITCH__
extern void wine_nx_runtime_trace( const char *msg );

static void say( const char *text, unsigned int a, unsigned int b )
{
    char line[160];
    snprintf( line, sizeof(line), "[YARG] trace helper: %s %#x %u", text, a, b );
    wine_nx_runtime_trace( line );
}

static Result write_request( const char *output )
{
    FsFileSystem *card = fsdevGetDeviceFileSystem( "sdmc" );
    struct trace_request request = { TRACE_MAGIC, (uintptr_t)&yarg_nx2_trace, sizeof(yarg_nx2_trace), "" };
    FsFile file;
    Result rc;

    if (!card) return MAKERESULT( Module_Libnx, LibnxError_NotInitialized );
    strncpy( request.output, output, sizeof(request.output) - 1 );
    fsFsDeleteFile( card, TRACE_REQUEST );
    if (R_FAILED( rc = fsFsCreateFile( card, TRACE_REQUEST, sizeof(request), 0 ) )) return rc;
    if (R_FAILED( rc = fsFsOpenFile( card, TRACE_REQUEST, FsOpenMode_Write, &file ) )) return rc;
    rc = fsFileWrite( &file, 0, &request, sizeof(request), FsWriteOption_Flush );
    fsFileClose( &file );
    return rc;
}

/* Has kaiHEN start the helper; 1 once the helper has read this program's memory. */
int yarg_nx2_trace_start( const char *output )
{
    HenPluginName name = { "yarg-trace" };
    HenPluginActionStatus status = { 0 };
    Service ro, hen;
    HenStatus version;
    Result rc;
    int i;

    yarg_nx2_trace.size = sizeof(yarg_nx2_trace);
    yarg_nx2_trace.place = (uintptr_t)&yarg_nx2_trace;
    __atomic_store_n( &yarg_nx2_trace.magic, TRACE_MAGIC, __ATOMIC_RELEASE );
    if (R_FAILED( rc = write_request( output ) )) { say( "no request on the card", rc, 0 ); return 0; }
    if (R_FAILED( rc = kaihenGetRoSession( &ro ) )) { say( "no session with RO", rc, 0 ); return 0; }
    if (R_FAILED( rc = kaihenOpenHomebrewSession( &ro, &hen ) )) { say( "no session with kaiHEN", rc, 0 ); return 0; }
    if (R_FAILED( rc = henGetStatus( &hen, &version ) )) say( "kaiHEN does not give its status", rc, 0 );
    rc = henRunPluginAction( &hen, &name, HenPluginAction_ForceRestart );
    if (R_FAILED( rc )) say( "kaiHEN did not start it", rc, 0 );
    else for (i = 0; i < 150; i++)
    {
        svcSleepThread( 100000000 );
        if (__atomic_load_n( &yarg_nx2_trace.helper, __ATOMIC_ACQUIRE )) break;
        rc = henGetPluginActionStatus( &hen, &status );
        if (R_FAILED( rc ) || (status.phase == HenPluginActionPhase_Finished && R_FAILED( status.result ))) break;
    }
    serviceClose( &hen );
    if (__atomic_load_n( &yarg_nx2_trace.helper, __ATOMIC_ACQUIRE )) { say( "it reads this program", 0, 0 ); return 1; }
    say( "it does not read this program; stage, result", R_FAILED( rc ) ? rc : status.result, status.stage );
    return 0;
}

void yarg_nx2_trace_stop(void)
{
    __atomic_store_n( &yarg_nx2_trace.done, 1, __ATOMIC_RELEASE );
    if (yarg_nx2_trace.helper) svcSleepThread( 100000000 );  /* it looks every 20 ms */
}
#endif
