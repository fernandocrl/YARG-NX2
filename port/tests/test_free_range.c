/* The search for free addresses (horizon_free_range.h as apply.py leaves it) against a
 * plain one that looks at every page.   gcc -I <autorun>/dlls/ntdll/unix test_free_range.c */
#undef NDEBUG
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "horizon_free_range.h"

typedef unsigned long long u64;
#define PAGES 4096
#define ALIGN 16  /* pages: 64 KB */
static unsigned char used[PAGES];
static unsigned int queries;
static u64 jit, jit_size;

static int model( void *context, u64 addr, struct horizon_region *r )
{
    u64 first = addr >> 12, last = first;

    (void)context;
    queries++;
    if (first >= PAGES)
    {
        r->addr = (u64)PAGES << 12; r->size = 0 - r->addr; r->type = 0;  /* up to the top */
        return 1;
    }
    while (first && used[first - 1] == used[first]) first--;
    while (last + 1 < PAGES && used[last + 1] == used[last]) last++;
    r->addr = first << 12; r->size = (last - first + 1) << 12; r->type = used[first];
    return 1;
}

static int one_block( void *context, u64 addr, struct horizon_region *r )
{
    (void)context;
    queries++;
    if (addr < jit) { r->addr = 0; r->size = jit; r->type = 0; }
    else if (addr < jit + jit_size) { r->addr = jit; r->size = jit_size; r->type = 8; }
    else { r->addr = jit + jit_size; r->size = 0 - r->addr; r->type = 0; }
    return 1;
}

/* Two parts of the map that nothing may go in, unmapped or not. */
static u64 barred[2][2];
static int model_barred( void *context, u64 addr, struct horizon_region *r )
{
    int i;
    if (!model( context, addr, r )) return 0;
    for (i = 0; i < 2; i++) if (barred[i][1]) horizon_region_exclude( r, addr, barred[i][0] << 12, barred[i][1] << 12 );
    assert( r->addr <= addr && (r->addr + r->size > addr || !(r->addr + r->size)) );
    return 1;
}

/* The console's log of build 23b: 12 GB for the heap at 0x7ca7000000, used up to 0x7ee1200000. */
static int heap_in_the_way( void *context, u64 addr, struct horizon_region *r )
{
    jit = 0x7ca7000000; jit_size = 0x23a200000;
    if (!one_block( context, addr, r )) return 0;
    horizon_region_exclude( r, addr, 0x7ca7000000, 0x300000000 );
    return 1;
}

static int is_free( long long page, u64 count )
{
    u64 i;
    for (i = 0; i < count; i++)
    {
        const u64 at = page + i;
        if (at < PAGES && used[at]) return 0;
        if (at - barred[0][0] < barred[0][1] || at - barred[1][0] < barred[1][1]) return 0;
    }
    return 1;
}

int main(void)
{
    unsigned int round, found = 0, none = 0;

    /* The console's log of build 19: 4 MB below 0x7effab0000 + 4 MB. */
    jit = 0x7efc4a9000; jit_size = 0x4000000;
    assert( horizon_next_free_start( 0x7effab0000, 0x400000, -0x10000, one_block, NULL ) == 0x7efc0a0000 );
    assert( queries <= 4 );
    queries = 0;
    assert( horizon_next_free_start( 0x7efc4a0000, 0x27000, 0x10000, one_block, NULL ) == 0x7f004b0000 );
    assert( queries <= 4 );
    assert( horizon_next_free_start( 0x7ef0000000, 0x27000, -0x10000, one_block, NULL ) == 0x7ef0000000 );

    queries = 0;
    assert( horizon_next_free_start( 0x7fa6dd0000, 0x400000, -0x10000, heap_in_the_way, NULL ) == 0x7ca6c00000 );
    assert( queries <= 4 );

    srand( 20 );
    for (round = 0; round < 200000; round++)
    {
        const u64 count = 1 + rand() % 96;
        const int down = rand() & 1;
        long long page = (rand() % (PAGES / ALIGN)) * ALIGN, want = page;
        u64 got;

        if (!(round % 100))
        {
            int blocks = rand() % 60;
            memset( used, 0, sizeof(used) );
            memset( barred, 0, sizeof(barred) );
            if (round % 200)
            {
                barred[0][0] = rand() % 2000; barred[0][1] = 1 + rand() % 800;
                barred[1][0] = 2800 + rand() % 900; barred[1][1] = rand() % 390;
            }
            while (blocks--)
            {
                int at = rand() % PAGES, size = 1 + rand() % 200, type = 1 + rand() % 3;
                while (size-- && at < PAGES) used[at++] = type;
            }
        }
        while (want >= 0 && !is_free( want, count )) want += down ? -ALIGN : ALIGN;
        got = horizon_next_free_start( (u64)page << 12, count << 12, down ? -0x10000 : 0x10000, model_barred, NULL );
        if (want < 0) { assert( !got ); none++; }
        else { assert( got == (u64)want << 12 ); found++; }
    }
    printf( "free range: %u places the same as the plain search, %u times none\n", found, none );
    return 0;
}
