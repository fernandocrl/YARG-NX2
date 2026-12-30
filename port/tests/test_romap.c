/* Runs horizon_romap.h against a model of Horizon's kernel and kaiHEN's RO.
 * SPDX-License-Identifier: LGPL-2.1-or-later
 *
 * The model refuses what the console refuses: partial unmaps, mapping over a
 * mapping, borrowed sources, an unknown permission, svcSetMemoryPermission on
 * AliasCode (R or RX pages), and more records than RO keeps for a program. */
#include <stdio.h>
#include <stdlib.h>
/* The threads held may own malloc's lock. */
static int held, holds;
static void no_heap( void ) { if (held) { puts( "FAIL heap used while threads are held" ); exit( 1 ); } }
static void *t_malloc( size_t n ) { no_heap(); return malloc( n ); }
static void *t_realloc( void *p, size_t n ) { no_heap(); return realloc( p, n ); }
static void t_free( void *p ) { no_heap(); free( p ); }
#define malloc t_malloc
#define realloc t_realloc
#define free t_free
#include "../src/horizon_romap.h"

#define BASE   ((uintptr_t)0x10000000)
#define SOURCE ((uintptr_t)0x80000000)
#define PAGES  256
#define RO_LIMIT 3584

enum { FREE, ALIAS_CODE, ALIAS_CODE_DATA };
struct page { int state, perm; uintptr_t source; };
static struct page pages[PAGES];
static int gone[PAGES];  /* went away with the threads running, since the last look */
static int borrowed[PAGES], clean[PAGES], fresh[PAGES];
static struct { uintptr_t addr, source; size_t size; } ro[RO_LIMIT];
static size_t ro_count;
static int fail_map, fail_protect;  /* fail the nth call from now, 0 never */

#define CHECK(x) do { if (!(x)) { printf( "FAIL %s:%d: %s\n", __FILE__, __LINE__, #x ); exit( 1 ); } } while (0)

static size_t at( uintptr_t a ) { return (a - BASE) / ROMAP_PAGE; }
static size_t from( uintptr_t a ) { return (a - SOURCE) / ROMAP_PAGE; }

static uint32_t m_map( void *c, uintptr_t addr, uintptr_t source, size_t size,
                       const struct romap_range *r, size_t count )
{
    size_t i, k, end = 0;
    (void)c;
    if (fail_map && !--fail_map) return 0xce01;
    CHECK( count && !((addr | source | size) & 0xfff) );
    if (ro_count == RO_LIMIT) return 0xcc01;
    for (i = 0; i < size / ROMAP_PAGE; i++)
        if (pages[at( addr ) + i].state != FREE || borrowed[from( source ) + i]) return 0xd401;
    for (k = 0; k < count; k++)
    {
        CHECK( r[k].size && r[k].offset >= end && r[k].offset + r[k].size <= size );
        CHECK( r[k].permission == ROMAP_R || r[k].permission == ROMAP_RW || r[k].permission == ROMAP_RX );
        end = r[k].offset + r[k].size;
    }
    for (i = 0; i < size / ROMAP_PAGE; i++)
    {
        struct page *p = &pages[at( addr ) + i];
        int perm = ROMAP_R;
        for (k = 0; k < count; k++)
            if (i * ROMAP_PAGE >= r[k].offset && i * ROMAP_PAGE < r[k].offset + r[k].size) perm = r[k].permission;
        p->state = perm == ROMAP_RW ? ALIAS_CODE_DATA : ALIAS_CODE;
        p->perm = perm;
        p->source = source + i * ROMAP_PAGE;
        borrowed[from( source ) + i] = 1;
        fresh[at( addr ) + i] = 0;
        if (perm == ROMAP_RX) CHECK( clean[from( source ) + i] );
    }
    ro[ro_count].addr = addr; ro[ro_count].source = source; ro[ro_count++].size = size;
    return 0;
}

static uint32_t m_unmap( void *c, uintptr_t addr, uintptr_t source, size_t size )
{
    size_t i, k;
    (void)c;
    for (k = 0; k < ro_count; k++) if (ro[k].addr == addr && ro[k].size == size && ro[k].source == source) break;
    if (k == ro_count) return 0x1ba0a;
    ro[k] = ro[--ro_count];
    for (i = 0; i < size / ROMAP_PAGE; i++)
    {
        memset( &pages[at( addr ) + i], 0, sizeof(struct page) );
        if (!held) gone[at( addr ) + i] = 1;
        borrowed[from( source ) + i] = clean[from( source ) + i] = 0;
    }
    return 0;
}

static uint32_t m_protect( void *c, uintptr_t addr, size_t size, uint32_t perm )
{
    size_t i;
    (void)c;
    if (fail_protect && !--fail_protect) return 0xce01;
    CHECK( perm == ROMAP_NONE || perm == ROMAP_R || perm == ROMAP_RW );
    for (i = 0; i < size / ROMAP_PAGE; i++)
        if (pages[at( addr ) + i].state != ALIAS_CODE_DATA ||
            pages[at( addr ) + i].perm != pages[at( addr )].perm) return 0xd401;
    for (i = 0; i < size / ROMAP_PAGE; i++) pages[at( addr ) + i].perm = perm;
    return 0;
}

static void m_flush( void *c, uintptr_t a, size_t n )
{
    size_t i;
    (void)c;
    for (i = 0; i < n / ROMAP_PAGE; i++) { CHECK( !borrowed[from( a ) + i] ); clean[from( a ) + i] = 1; }
}
static void m_invalidate( void *c, uintptr_t a, size_t n )
{
    size_t i;
    (void)c;
    for (i = 0; i < n / ROMAP_PAGE; i++) fresh[at( a ) + i] = 1;
}

static void m_hold( void *c, uintptr_t a, size_t n, uintptr_t r, size_t rn )
{
    (void)c;
    CHECK( !held && a >= r && a + n <= r + rn );
    held = 1;
    holds++;
}
static void m_release( void *c ) { (void)c; CHECK( held ); held = 0; }

static const struct romap_ops ops = { m_map, m_unmap, m_protect, m_flush, m_invalidate, m_hold, m_release };

static void reset( struct romap *m )
{
    size_t i;
    for (i = 0; i < m->count; i++) free( m->records[i].perms );
    free( m->records );
    free( m->ranges );
    memset( gone, 0, sizeof(gone) );
    memset( pages, 0, sizeof(pages) ); memset( borrowed, 0, sizeof(borrowed) );
    memset( clean, 0, sizeof(clean) ); memset( fresh, 0, sizeof(fresh) );
    ro_count = 0; fail_map = fail_protect = 0;
    romap_init( m, &ops, NULL );
}

/* expected[i]: the permission of page i, -1 where nothing is mapped. */
static int expected[PAGES];
static uintptr_t expected_source[PAGES];
static void verify( struct romap *m )
{
    size_t i;
    CHECK( m->count == ro_count && !held );
    for (i = 0; i < PAGES; i++) { CHECK( !gone[i] || expected[i] < 0 ); gone[i] = 0; }
    for (i = 1; i < m->count; i++) CHECK( m->records[i - 1].addr + m->records[i - 1].size <= m->records[i].addr );
    for (i = 0; i < PAGES; i++)
    {
        CHECK( (pages[i].state != FREE) == (expected[i] >= 0) );
        if (expected[i] < 0) continue;
        CHECK( pages[i].perm == expected[i] && pages[i].source == expected_source[i] );
        if (expected[i] == ROMAP_RX) CHECK( fresh[i] );
    }
}

static unsigned rnd( void ) { static unsigned s = 2463534242u; s ^= s << 13; s ^= s >> 17; s ^= s << 5; return s; }

int main( void )
{
    static const uint32_t perms[] = { ROMAP_NONE, ROMAP_R, ROMAP_RW, ROMAP_RX };
    struct romap m = {0};
    unsigned long round, done = 0, refused = 0, i;

    /* An image as Wine loads one: written, then its sections protected. */
    reset( &m );
    CHECK( !romap_map( &m, BASE, SOURCE, 16 * ROMAP_PAGE, ROMAP_RW ) );
    CHECK( !romap_protect( &m, BASE, ROMAP_PAGE, ROMAP_R ) && m.requests == 1 );
    CHECK( !romap_protect( &m, BASE + ROMAP_PAGE, 8 * ROMAP_PAGE, ROMAP_RX ) && m.requests == 3 );
    CHECK( pages[0].perm == ROMAP_R && pages[1].perm == ROMAP_RX && pages[9].perm == ROMAP_RW );
    /* The same again costs nothing; data beside code needs no request. */
    CHECK( !romap_protect( &m, BASE + ROMAP_PAGE, 8 * ROMAP_PAGE, ROMAP_RX ) && m.requests == 3 );
    CHECK( !romap_protect( &m, BASE + 9 * ROMAP_PAGE, 2 * ROMAP_PAGE, ROMAP_NONE ) && m.requests == 3 );
    CHECK( ro_count == 1 );
    /* A hole in the middle leaves two records with their permissions. */
    CHECK( !romap_unmap( &m, BASE + 4 * ROMAP_PAGE, SOURCE + 4 * ROMAP_PAGE, ROMAP_PAGE ) );
    CHECK( ro_count == 2 && pages[4].state == FREE && pages[3].perm == ROMAP_RX && pages[9].perm == ROMAP_NONE );
    /* Refusals. */
    CHECK( romap_map( &m, BASE, SOURCE + 32 * ROMAP_PAGE, ROMAP_PAGE, ROMAP_RW ) );
    CHECK( romap_unmap( &m, BASE, SOURCE + ROMAP_PAGE, ROMAP_PAGE ) );
    CHECK( romap_unmap( &m, BASE + 3 * ROMAP_PAGE, SOURCE + 3 * ROMAP_PAGE, 2 * ROMAP_PAGE ) );
    CHECK( romap_protect( &m, BASE + 1, ROMAP_PAGE, ROMAP_R ) );

    /* Failed remap: the old permissions come back. */
    fail_map = 1;
    CHECK( romap_protect( &m, BASE + 5 * ROMAP_PAGE, ROMAP_PAGE, ROMAP_RW ) );
    CHECK( ro_count == 2 && pages[5].perm == ROMAP_RX );
    /* Failed split, at the left and at the right part. */
    for (i = 1; i <= 2; i++)
    {
        fail_map = (int)i;
        CHECK( romap_unmap( &m, BASE + 7 * ROMAP_PAGE, SOURCE + 7 * ROMAP_PAGE, ROMAP_PAGE ) );
        CHECK( ro_count == 2 && m.count == 2 && pages[7].perm == ROMAP_RX && pages[10].perm == ROMAP_NONE );
    }

    /* Random operations against a page by page model, with faults injected. */
    reset( &m );
    for (i = 0; i < PAGES; i++) expected[i] = -1;
    for (round = 0; round < 200000; round++)
    {
        size_t start = rnd() % PAGES, count = 1 + rnd() % 24, k;
        uint32_t perm = perms[rnd() % 4], rc;
        int inject = rnd() % 50 == 0;

        unsigned kind = rnd() % 3;

        if (start + count > PAGES) count = PAGES - start;
        /* Mostly ranges that lie in one record, which is what Wine asks for. */
        if (kind && m.count && rnd() % 10)
        {
            const struct romap_record *r = &m.records[rnd() % m.count];
            size_t length = r->size / ROMAP_PAGE, offset = rnd() % length;

            start = at( r->addr ) + offset;
            count = 1 + rnd() % (length - offset);
        }
        switch (kind)
        {
        case 0:
        {
            /* The source is the same page index, so it is free when the target is. */
            int busy = 0;
            for (k = 0; k < count; k++) busy |= expected[start + k] >= 0;
            if (inject) fail_map = 1;
            rc = romap_map( &m, BASE + start * ROMAP_PAGE, SOURCE + start * ROMAP_PAGE, count * ROMAP_PAGE, perm );
            CHECK( busy || inject ? rc != 0 : rc == 0 );
            if (!rc) for (k = 0; k < count; k++)
            {
                expected[start + k] = perm;
                expected_source[start + k] = SOURCE + (start + k) * ROMAP_PAGE;
            }
            break;
        }
        case 1:
            if (inject) fail_map = 1;
            rc = romap_protect( &m, BASE + start * ROMAP_PAGE, count * ROMAP_PAGE, perm );
            if (!rc) for (k = 0; k < count; k++) { CHECK( expected[start + k] >= 0 ); expected[start + k] = perm; }
            break;
        default:
            if (inject) fail_map = 1 + rnd() % 2;
            rc = romap_unmap( &m, BASE + start * ROMAP_PAGE, SOURCE + start * ROMAP_PAGE, count * ROMAP_PAGE );
            if (!rc) for (k = 0; k < count; k++) { CHECK( expected[start + k] >= 0 ); expected[start + k] = -1; }
        }
        if (rc) refused++; else done++;
        fail_map = 0;
        verify( &m );
    }
    CHECK( done > round / 3 );  /* the test has to test something */
    printf( "ok: %lu operations done, %lu refused, peak %zu records, %llu requests, %llu light changes\n",
            done, refused, m.peak, (unsigned long long)m.requests, (unsigned long long)m.light );
    reset( &m );
    free( m.records );
    printf( "neighbours never went away with threads running; held %d times\n", holds );
    CHECK( holds > 1000 );
    return 0;
}
