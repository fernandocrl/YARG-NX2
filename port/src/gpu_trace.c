/* SPDX-License-Identifier: LGPL-2.1-or-later
 * What the graphics driver asks of the console, in the log. The driver is a
 * finished library that logs nothing by itself, and a refusal can end the
 * process, so the linker sends its service calls through here: each is named
 * before it is made, and its result after. See gpu_trace.cmake in apply.py. */
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/iosupport.h>
#include <switch.h>
#include "switch2/services/gsv.h"
#include "switch2/services/vi2.h"

extern void wine_nx_runtime_trace( const char *msg );

enum { FIRST = 24, FAILURES = 100, MESSAGES = 600 };
static bool tracing;

void yarg_nx2_gpu_step( const char *step )
{
    char line[160];

    snprintf( line, sizeof(line), "[GPU] %s", step );
    wine_nx_runtime_trace( line );
}

static bool begin( unsigned int *calls, const char *name, unsigned long long detail )
{
    char line[160];

    if (!__atomic_load_n( &tracing, __ATOMIC_RELAXED )) return false;
    if (__atomic_load_n( calls, __ATOMIC_RELAXED ) >= FIRST ||
        __atomic_fetch_add( calls, 1, __ATOMIC_RELAXED ) >= FIRST) return false;
    snprintf( line, sizeof(line), "[GPU] %s %#llx", name, detail );
    wine_nx_runtime_trace( line );
    return true;
}

static void end( bool said, const char *name, unsigned long long detail, Result rc )
{
    static unsigned int failures;
    char line[160];

    if (!said && (R_SUCCEEDED( rc ) || !__atomic_load_n( &tracing, __ATOMIC_RELAXED ) ||
                  __atomic_fetch_add( &failures, 1, __ATOMIC_RELAXED ) >= FAILURES)) return;
    snprintf( line, sizeof(line), "[GPU] %s %#llx = %#x", name, detail, (unsigned int)rc );
    wine_nx_runtime_trace( line );
}

#define TRACE( name, params, args, detail ) \
    Result __real_##name params; \
    Result __wrap_##name params; \
    Result __wrap_##name params \
    { \
        static unsigned int calls; \
        const unsigned long long what = (unsigned long long)(detail); \
        const bool said = begin( &calls, #name, what ); \
        const Result rc = __real_##name args; \
        end( said, #name, what, rc ); \
        return rc; \
    }

TRACE( nvInitialize, (void), (), 0 )
TRACE( nvOpen, (u32 *fd, const char *path), (fd, path), strlen( path ) )
TRACE( nvIoctl, (u32 fd, u32 request, void *arg), (fd, request, arg), request )
TRACE( nvIoctl2, (u32 fd, u32 request, void *arg, const void *in, size_t size), (fd, request, arg, in, size), request )
TRACE( nvIoctl3, (u32 fd, u32 request, void *arg, void *out, size_t size), (fd, request, arg, out, size), request )
TRACE( nvQueryEvent, (u32 fd, u32 id, Event *event), (fd, id, event), id )
TRACE( gsvOpenSync, (GsvSync *sync), (sync), 0 )
TRACE( gsvRegisterFrame, (u64 mode, u64 *permitted), (mode, permitted), mode )
TRACE( gsvOpenGpu, (GsvGpu *gpu), (gpu), 0 )
TRACE( gsvGpuGetSlotRange, (GsvGpu *gpu, u32 *first, u32 *last), (gpu, first, last), 0 )
TRACE( gsvGpuCreateSlotEvent, (GsvGpu *gpu, u32 slot, Event *event, bool clear), (gpu, slot, event, clear), slot )
TRACE( gsvGpuOpenWorker, (GsvGpu *gpu, u32 slot, Event *event), (gpu, slot, event), slot )
TRACE( gsvGpuRegisterClient, (GsvGpu *gpu, u64 name, u8 *client), (gpu, name, client), name )
TRACE( gsvGpuCreateVm, (GsvGpu *gpu, u32 *vm), (gpu, vm), 0 )
TRACE( gsvGpuGetVmUserRanges, (GsvGpu *gpu, u32 vm, GsvGpuVaRange ranges[4], u32 *count), (gpu, vm, ranges, count), vm )
TRACE( gsvGpuGetVmGsvRange, (GsvGpu *gpu, u32 vm, GsvGpuVaRange *range), (gpu, vm, range), vm )
TRACE( gsvRegisterVm, (u32 vm), (vm), vm )
TRACE( gsvGpuRegisterMemory, (GsvGpu *gpu, u64 address, u64 size, u8 client, u32 *id), (gpu, address, size, client, id), size )
TRACE( gsvGpuMap, (GsvGpu *gpu, const GsvGpuMapping *mapping, u32 slot, u8 *kind), (gpu, mapping, slot, kind), slot )
TRACE( gsvSyncAllocateSlot, (GsvSync *sync, u32 *slot), (sync, slot), 0 )
TRACE( gsvSyncCreateEvent, (GsvSync *sync, u32 slot, Event *event, bool clear), (sync, slot, event, clear), slot )
TRACE( gsvGetImageSize, (const GsvImageLayout *layout, u64 *size), (layout, size), 0 )
TRACE( gsvReserveImageMemory, (u8 type, u64 size, u32 *id), (type, size, id), size )
TRACE( gsvRegisterImageMemory, (u32 id, u64 address, u64 size, u32 handle, u64 offset), (id, address, size, handle, offset), size )
TRACE( gsvCreateImage, (const GsvImageLayout *layout, u32 memory, u32 *image), (layout, memory, image), memory )
TRACE( gsvCreateDisplayAlias, (u32 image, u32 count), (image, count), image )
TRACE( gsvDestroyDisplayAlias, (u32 image), (image), image )
TRACE( gsvDestroyImage, (u32 image), (image), image )
TRACE( gsvReleaseImageMemory, (u32 memory), (memory), memory )
TRACE( vi2GetLayerAvailability, (Vi2Layer *layer, u64 *slots), (layer, slots), 0 )
TRACE( vi2PresentLayer, (Vi2Layer *layer, u8 slot, u32 image, const Vi2PresentOptions *options, const Vi2Dependency *producer,
                         u64 *slots, Vi2Dependency *release),
       (layer, slot, image, options, producer, slots, release), image )
TRACE( vi2UnregisterLayerImage, (Vi2Layer *layer, u8 slot, const Vi2PresentOptions *options, u64 *slots, Vi2Dependency *release),
       (layer, slot, options, slots, release), slot )

/* Mesa writes its messages to stderr, which nothing shows on the console. */
static ssize_t stderr_write( struct _reent *reent, void *fd, const char *text, size_t length )
{
    static unsigned int messages;
    char line[512];
    size_t used = length;

    (void)reent;
    (void)fd;
    while (used && (text[used - 1] == '\n' || text[used - 1] == '\r')) used--;
    if (used && __atomic_fetch_add( &messages, 1, __ATOMIC_RELAXED ) < MESSAGES)
    {
        snprintf( line, sizeof(line), "[MESA] %.*s", (int)(used < 480 ? used : 480), text );
        wine_nx_runtime_trace( line );
    }
    return length;
}

/* Before the driver opens the graphics card, with the text console closed. */
void yarg_nx2_gpu_trace_start( void )
{
    static const devoptab_t device = { .name = "mesa", .write_r = stderr_write };

    if (__atomic_exchange_n( &tracing, true, __ATOMIC_ACQ_REL )) return;
    devoptab_list[STD_ERR] = &device;
    setenv( "MESA_LOG_LEVEL", "debug", 0 );
}
