/*
 * horizon_romap.h on the console: kaiHEN's RO makes the mappings, and the
 * process changes the permissions of its data pages itself.
 *
 * SPDX-License-Identifier: LGPL-2.1-or-later
 *
 * Included once, by horizon.c.
 */
#ifndef HORIZON_RO_H
#define HORIZON_RO_H

#include <pthread.h>
#include <stdio.h>
#include <switch.h>
/* kaihen.h uses C11's static_assert; Autorun is built as gnu99. */
#ifndef static_assert
#define static_assert _Static_assert
#endif
#include <kaihen.h>

#include "horizon_romap.h"

_Static_assert( sizeof(struct romap_range) == sizeof(KaihenJitImageRange), "RO's range layout" );
_Static_assert( offsetof( struct romap_range, permission ) == offsetof( KaihenJitImageRange, permission ),
                "RO's range layout" );
_Static_assert( (int)ROMAP_R == (int)Perm_R && (int)ROMAP_RW == (int)Perm_Rw && (int)ROMAP_RX == (int)Perm_Rx,
                "Horizon's permissions" );

/* RO keeps 4096 mappings, 512 of them for other programs. */
#define HORIZON_RO_LIMIT 3584

extern void wine_nx_runtime_trace( const char *msg ) __attribute__((weak));

static struct romap horizon_ro_records;
static pthread_mutex_t horizon_ro_mutex = PTHREAD_MUTEX_INITIALIZER;

static uint32_t horizon_ro_op_map( void *context, uintptr_t addr, uintptr_t source, size_t size,
                                   const struct romap_range *ranges, size_t count )
{
    (void)context;
    return kaihenMapJitImage( (void *)addr, (void *)source, size, (const KaihenJitImageRange *)ranges, count );
}

static uint32_t horizon_ro_op_unmap( void *context, uintptr_t addr, uintptr_t source, size_t size )
{
    (void)context;
    return kaihenUnmapJitImage( (void *)addr, (void *)source, size );
}

static uint32_t horizon_ro_op_protect( void *context, uintptr_t addr, size_t size, uint32_t permission )
{
    (void)context;
    return svcSetMemoryPermission( (void *)addr, size, permission );
}

static void horizon_ro_op_flush( void *context, uintptr_t addr, size_t size )
{
    (void)context;
    armDCacheFlush( (void *)addr, size );
}

static void horizon_ro_op_invalidate( void *context, uintptr_t addr, size_t size )
{
    (void)context;
    armICacheInvalidate( (void *)addr, size );
}

/* horizon-wine/source/last_steps.h */
extern void yarg_nx2_hold_threads( uintptr_t addr, size_t size, uintptr_t record, size_t record_size ) __attribute__((weak));
extern void yarg_nx2_release_threads(void) __attribute__((weak));
extern void yarg_nx2_report_hold(void) __attribute__((weak));

static void horizon_ro_op_hold( void *context, uintptr_t addr, size_t size, uintptr_t record, size_t record_size )
{
    (void)context;
    if (yarg_nx2_hold_threads) yarg_nx2_hold_threads( addr, size, record, record_size );
}

static void horizon_ro_op_release( void *context )
{
    (void)context;
    if (yarg_nx2_release_threads) yarg_nx2_release_threads();
}

static const struct romap_ops horizon_ro_ops =
{
    horizon_ro_op_map, horizon_ro_op_unmap, horizon_ro_op_protect, horizon_ro_op_flush, horizon_ro_op_invalidate,
    horizon_ro_op_hold, horizon_ro_op_release
};

static int horizon_ro_available(void)
{
    Service ro;

    return R_SUCCEEDED( kaihenGetRoSession( &ro ) );
}

/* Says when the program gets close to what RO keeps, once for each step. */
static void horizon_ro_report_locked( Result rc )
{
    static size_t reported;
    static unsigned int failures;
    char line[224];

    if (!&wine_nx_runtime_trace) return;
    if (R_FAILED(rc) ? ++failures > 32 : horizon_ro_records.count < reported + 512) return;
    if (R_SUCCEEDED(rc)) reported = horizon_ro_records.count;
    snprintf( line, sizeof(line), "[RO] %s rc=%#x: %zu of %u mappings, %llu requests, %llu to change code, %llu without RO",
              R_FAILED(rc) ? "failed" : "in use", rc, horizon_ro_records.count, HORIZON_RO_LIMIT,
              (unsigned long long)horizon_ro_records.requests, (unsigned long long)horizon_ro_records.remaps,
              (unsigned long long)horizon_ro_records.light );
    wine_nx_runtime_trace( line );
}

static Result horizon_ro_map( void *addr, void *source, size_t size, u32 permission )
{
    Result rc;

    pthread_mutex_lock( &horizon_ro_mutex );
    if (!horizon_ro_records.ops) romap_init( &horizon_ro_records, &horizon_ro_ops, NULL );
    rc = romap_map( &horizon_ro_records, (uintptr_t)addr, (uintptr_t)source, size, permission );
    horizon_ro_report_locked( rc );
    pthread_mutex_unlock( &horizon_ro_mutex );
    return rc;
}

static Result horizon_ro_unmap( void *addr, void *source, size_t size )
{
    Result rc;

    pthread_mutex_lock( &horizon_ro_mutex );
    rc = romap_unmap( &horizon_ro_records, (uintptr_t)addr, (uintptr_t)source, size );
    if (R_FAILED(rc)) horizon_ro_report_locked( rc );
    pthread_mutex_unlock( &horizon_ro_mutex );
    if (yarg_nx2_report_hold) yarg_nx2_report_hold();
    return rc;
}

static Result horizon_ro_protect( void *addr, size_t size, u32 permission )
{
    Result rc;

    pthread_mutex_lock( &horizon_ro_mutex );
    rc = romap_protect( &horizon_ro_records, (uintptr_t)addr, size, permission );
    if (R_FAILED(rc)) horizon_ro_report_locked( rc );
    pthread_mutex_unlock( &horizon_ro_mutex );
    if (yarg_nx2_report_hold) yarg_nx2_report_hold();
    return rc;
}

#endif /* HORIZON_RO_H */
