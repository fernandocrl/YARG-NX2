#!/usr/bin/env python3
"""Runs horizon.c's commit, decommit and unmap code, with the port's changes and
its real RO records, on real memory: check_commit.py <patched autorun>

Whatever the program does to its memory, its contents must be right, RO must
hold few mappings, and pages it still uses must never go away for a moment."""
import pathlib, re, subprocess, sys, tempfile

unix = pathlib.Path(sys.argv[1]) / "dlls/ntdll/unix"
source = (unix / "horizon.c").read_text()


def function(name):
    match = re.search("^(?:static |int )[^\n;]*\\b" + name + r"\([^;{]*?\)\s*\n\{", source, re.M)
    assert match, name
    i, depth = match.end(), 1
    while depth:
        depth += (source[i] == "{") - (source[i] == "}")
        i += 1
    return source[match.start():i] + "\n"


code = r'''
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <pthread.h>
#include <stdio.h>
#include <sys/mman.h>
#include <unistd.h>
#include "horizon_romap.h"
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define EXEC 4
#define min(a,b) ((a) < (b) ? (a) : (b))
#define max(a,b) ((a) > (b) ? (a) : (b))
#define horizon_trace(...) ((void)0)
#define WARN(...) ((void)0)
#define HORIZON_COMMIT_CHUNK ((size_t)0x10000)
#define YARG_NX2_COMMIT_CHUNK ((size_t)0x100000)
#define ARENA ((size_t)64 << 20)
#define HEAP ((size_t)512 << 20)
#define PAGE ((size_t)4096)
#define PAGES (ARENA / PAGE)
enum { SECTION_NONE, SECTION_ALIASED, SECTION_HOLE, SECTION_ANCHOR, SECTION_NATIVE };
typedef int VirtmemReservation;
struct horizon_backing { void *heap_addr, *code_addr; size_t size; unsigned int refs; int fd; int bit; };
struct horizon_mapping { void *addr; size_t size, source_offset; int prot; struct horizon_backing *backing;
    VirtmemReservation *reservation; void *section; unsigned char section_state; struct { int fd; } *file; off_t file_offset; struct horizon_mapping *next; };
static struct horizon_mapping *all;
static VirtmemReservation token;
static pthread_mutex_t mapping_mutex = PTHREAD_MUTEX_INITIALIZER;
static char *arena, *heap; static int memfd; static struct romap ro;
static unsigned char want[PAGES];             /* 0: not committed, or what the page holds */
static char *busy_start, *busy_end;           /* what the program is giving up */
static size_t remap_limit, small_heap;
static unsigned char used[HEAP / PAGE];

static uint32_t op_map( void *c, uintptr_t a, uintptr_t s, size_t n, const struct romap_range *r, size_t k )
{ (void)c; (void)r; (void)k;
  assert( mmap( (void *)a, n, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_FIXED, memfd, s - (uintptr_t)heap ) == (void *)a ); return 0; }
static uint32_t op_unmap( void *c, uintptr_t a, uintptr_t s, size_t n )
{ size_t i; (void)c; (void)s;
  for (i = 0; i < n; i += PAGE)
      if (want[(a + i - (uintptr_t)arena) / PAGE]) assert( (char *)a + i >= busy_start && (char *)a + i < busy_end );
  assert( mmap( (void *)a, n, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED, -1, 0 ) == (void *)a ); return 0; }
static uint32_t op_protect( void *c, uintptr_t a, size_t n, uint32_t p )
{ (void)c; return mprotect( (void *)a, n, p ) ? 1 : 0; }
static void op_flush( void *c, uintptr_t a, size_t n ) { (void)c; (void)a; (void)n; }
static const struct romap_ops ops = { op_map, op_unmap, op_protect, op_flush, op_flush };

static void virtmemLock(void) {} static void virtmemUnlock(void) {}
static VirtmemReservation *reserve_fixed_range( void *a, size_t n ) { (void)a; (void)n; return &token; }
static void remove_reservation( VirtmemReservation *r ) { (void)r; }
static void inherit_file_source( struct horizon_mapping *a, const struct horizon_mapping *b ) { (void)a; (void)b; }
static void list_add_mapping( struct horizon_mapping *m ) { m->next = all; all = m; }
static void list_remove_mapping( struct horizon_mapping *m )
{ struct horizon_mapping **p = &all; while (*p != m) p = &(*p)->next; *p = m->next; }
static struct horizon_mapping *find_overlap_mapping( void *a, size_t n )
{ struct horizon_mapping *m, *f = NULL; char *s = a;
  for (m = all; m; m = m->next)
      if ((char *)m->addr < s + n && s < (char *)m->addr + m->size && (!f || m->addr < f->addr)) f = m;
  return f; }
static struct horizon_mapping *alloc_mapping( void *a, size_t n, struct horizon_backing *b, size_t o, VirtmemReservation *r, int p )
{ struct horizon_mapping *m = calloc( 1, sizeof(*m) ); m->addr = a; m->size = n; m->backing = b; m->source_offset = o;
  m->reservation = r; m->prot = p; if (b) b->refs++; return m; }
static void free_mapping( struct horizon_mapping *m ) { free( m ); }
static void release_backing( struct horizon_backing *b )
{ if (--b->refs) return; memset( used + ((char *)b->heap_addr - heap) / PAGE, 0, b->size / PAGE ); free( b ); }
static int map_backing_at( void *a, size_t n, int prot, int fd, off_t o, int flags, int e )
{ size_t i, run = 0; struct horizon_backing *b; (void)fd; (void)o; (void)flags; (void)e;
  if (small_heap && n > small_heap) { errno = ENOMEM; return -1; }
  for (i = 0; i < HEAP / PAGE && run < n / PAGE; i++) run = used[i] ? 0 : run + 1;
  assert( run == n / PAGE );
  b = calloc( 1, sizeof(*b) ); b->heap_addr = heap + (i - run) * PAGE; b->code_addr = a; b->size = n; b->fd = -1;
  memset( used + i - run, 1, run ); memset( b->heap_addr, 0, n );
  assert( !romap_map( &ro, (uintptr_t)a, (uintptr_t)b->heap_addr, n, prot ) );
  list_add_mapping( alloc_mapping( a, n, b, 0, NULL, prot ) ); return 0; }
static int unmap_code_memory_range( void *a, void *s, size_t n )
{ remap_limit++; assert( !romap_unmap( &ro, (uintptr_t)a, (uintptr_t)s, n ) ); return 0; }
static int protect_code_mapping( struct horizon_mapping *m, int prot )
{ assert( !romap_protect( &ro, (uintptr_t)m->addr, m->size, prot ) ); m->prot = prot; return 0; }
static int add_reservation_mapping_locked( void *a, size_t n )
{ assert( !find_overlap_mapping( a, n ) ); list_add_mapping( alloc_mapping( a, n, NULL, 0, &token, PROT_NONE ) ); return 0; }
static int change_section_range( struct horizon_mapping *m, char *s, size_t n, int st, int p ) { (void)m; (void)s; (void)n; (void)st; (void)p; abort(); }
static int protect_section_range( struct horizon_mapping *m, char *s, size_t n, int p ) { (void)m; (void)s; (void)n; (void)p; abort(); }
#ifndef MAP_ANON
#define MAP_ANON MAP_ANONYMOUS
#endif
'''
for name in ("replace_reservation_mapping", "change_reservation_mapping", "split_reservation_mapping",
             "reservation_mapping_piece", "protect_reservation_mapping", "merge_backing_pieces", "split_backing_mapping",
             "split_backing_mapping_metadata", "unmap_range_locked", "protect_range_locked", "horizon_decommit"):
    code += function(name)
code += r'''
static void check(void)
{ size_t i, j; for (i = 0; i < PAGES; i++) if (want[i]) for (j = 0; j < PAGE; j += 511) assert( (unsigned char)arena[i * PAGE + j] == want[i] ); }
static void commit( size_t first, size_t count, int value )
{ size_t i, j; assert( !protect_range_locked( arena + first * PAGE, count * PAGE, PROT_READ | PROT_WRITE ) );
  for (i = first; i < first + count; i++)
  { if (!want[i]) for (j = 0; j < PAGE; j += 127) assert( !arena[i * PAGE + j] );
    memset( arena + i * PAGE, value, PAGE ); want[i] = value; } }
static void done( size_t first, size_t count ) { memset( want + first, 0, count ); busy_start = busy_end = NULL; }
static void start( size_t first, size_t count ) { busy_start = arena + first * PAGE; busy_end = busy_start + count * PAGE; }
int main(void)
{
    size_t i, most = 0;
    memfd = memfd_create( "heap", 0 ); assert( !ftruncate( memfd, HEAP ) );
    heap = mmap( NULL, HEAP, PROT_READ | PROT_WRITE, MAP_SHARED, memfd, 0 );
    arena = mmap( NULL, ARENA + YARG_NX2_COMMIT_CHUNK, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0 );
    arena = (char *)(((uintptr_t)arena + YARG_NX2_COMMIT_CHUNK - 1) & ~(YARG_NX2_COMMIT_CHUNK - 1));
    romap_init( &ro, &ops, NULL );
    add_reservation_mapping_locked( arena, ARENA );
    /* As the game did it: 64 KB at a time. */
    for (i = 0; i < PAGES; i += 16) commit( i, 16, 7 );
    printf( "64 MB committed by 64 KB: %zu RO mappings\n", ro.count ); assert( ro.count == 64 );
    /* A part given up stays mapped, a whole one does not. */
    start( 16, 16 ); assert( !horizon_decommit( arena + 16 * PAGE, 16 * PAGE ) ); done( 16, 16 ); check(); assert( ro.count == 64 );
    start( 256, 512 ); assert( !horizon_decommit( arena + 256 * PAGE, 512 * PAGE ) ); done( 256, 512 ); check(); assert( ro.count == 62 );
    commit( 16, 16, 9 ); commit( 300, 1, 9 ); check();
    /* Whole release: one request for each mapping. */
    remap_limit = 0; start( 0, PAGES ); assert( !unmap_range_locked( arena, ARENA ) ); done( 0, PAGES );
    assert( remap_limit == 63 && !ro.count ); add_reservation_mapping_locked( arena, ARENA );
    /* Too little memory in one piece: 64 KB. */
    small_heap = HORIZON_COMMIT_CHUNK; commit( 5, 1, 3 ); check();
    assert( ro.count == 1 && ro.records[0].size == HORIZON_COMMIT_CHUNK ); small_heap = 0;
    srand( 14 );
    for (i = 0; i < 6000; i++)
    {
        size_t first = rand() % PAGES, count = 1 + rand() % (rand() % 8 ? 40 : 1500);
        if (first + count > PAGES) count = PAGES - first;
        if (rand() % 5 < 3) commit( first, count, 1 + rand() % 255 );
        else if (rand() % 60)
        { start( first, count ); assert( !horizon_decommit( arena + first * PAGE, count * PAGE ) ); done( first, count ); }
        else
        { start( 0, PAGES ); assert( !unmap_range_locked( arena, ARENA ) ); done( 0, PAGES ); add_reservation_mapping_locked( arena, ARENA ); }
        most = max( most, ro.count );
        if (!(i % 20)) check();
    }
    check();
    printf( "6000 random commits, decommits and releases: right contents, at most %zu RO mappings\n", most );
    assert( most <= 90 );
    return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    c, exe = pathlib.Path(tmp) / "commit.c", pathlib.Path(tmp) / "commit"
    c.write_text(code)
    subprocess.run(["gcc", "-std=gnu11", "-g", "-O1", "-w", "-D__SWITCH2__", "-I", str(unix), str(c), "-o", str(exe), "-lpthread"], check=True)
    subprocess.run([str(exe)], check=True, timeout=55)
