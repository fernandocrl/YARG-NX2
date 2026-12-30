/* The table against a plain model: lowest free place, shared copies, one close per open, errors. */
#define dup t_dup
#define dup2 t_dup2
#include "../../src/open_files.c"
#include <assert.h>
#include <stdio.h>
#include <string.h>
static struct _reent re; struct _reent *__getreent(void) { return &re; }
static int closed[1 << 20], next_id, opened;
static int on_close( struct _reent *r, void *p ) { assert( r->deviceData == &next_id ); closed[*(int *)p]++; return 0; }
static const devoptab_t std, dev = { sizeof(int), on_close, &next_id };
const devoptab_t *devoptab_list[] = { &std, &std, &std, &dev };
static int model[PLACES], refs[1 << 20];
static int low(void) { for (int i = 0; i < PLACES; i++) if (!model[i]) return i; return -1; }
static int open_one(void)
{
    int want = low(), fd = __alloc_handle( 3 );
    assert( fd == want );
    if (fd != -1) { *(int *)__get_handle( fd )->fileStruct = ++next_id; model[fd] = next_id; refs[next_id] = 1; opened++; }
    return fd;
}
static void close_one( int fd )
{
    int id = model[fd], ret = _close_r( &re, fd );
    assert( ret == (id ? 0 : -1) );
    if (id > 0) assert( closed[id] == !--refs[id] );
    model[fd] = 0;
}
static void *worker( void *arg )
{
    unsigned int s = (size_t)arg; struct _reent r;
    for (int i = 0; i < 200000; i++)
    {
        int a = __alloc_handle( 3 ), b; assert( a > 2 ); *(int *)__get_handle( a )->fileStruct = 0;
        b = t_dup( a ); assert( b > 2 && b != a && __get_handle( a ) == __get_handle( b ) );
        if (rand_r( &s ) & 1) { int c = a; a = b; b = c; }
        assert( !_close_r( &r, a ) && __get_handle( b ) && !_close_r( &r, b ) );
    }
    return NULL;
}
int main(void)
{
    int now, most, before; pthread_t t[8];
    model[0] = model[1] = model[2] = -1;
    while (open_one() != -1) ;
    assert( errno == ENFILE && opened == PLACES - 3 );
    errno = 0; assert( t_dup( 5 ) == -1 && errno == EMFILE );
    for (int i = 3; i < PLACES; i++) close_one( i );
    errno = 0; assert( t_dup( 5 ) == -1 && errno == EBADF && t_dup( PLACES ) == -1 && t_dup( -1 ) == -1 );
    for (int i = 0; i < 300000; i++)
    {
        int fd = 3 + rand() % 1200, k = rand() % 100;
        if (k < 40) open_one();
        else if (k < 55 && model[fd]) { int want = low(), n = t_dup( fd ); assert( n == want ); if (n != -1) { model[n] = model[fd]; refs[model[fd]]++; } }
        else if (k < 60 && model[fd])
        {
            int to = 3 + rand() % 1200, old = model[to]; assert( t_dup2( fd, to ) == to );
            if (to != fd) { refs[model[fd]]++; if (old) assert( closed[old] == !--refs[old] ); model[to] = model[fd]; }
        }
        else close_one( fd );
        if (model[fd] > 0) assert( *(int *)__get_handle( fd )->fileStruct == model[fd] ); else assert( !__get_handle( fd ) );
    }
    for (int i = 1000; i < PLACES; i++) close_one( i );  /* room for the threads */
    before = 0; for (int i = 0; i < PLACES; i++) before += !!model[i];
    wine_nx_open_files( &now, &most ); assert( now == before && most == PLACES );
    for (size_t i = 0; i < 8; i++) pthread_create( t + i, NULL, worker, (void *)(i + 1) );
    for (int i = 0; i < 8; i++) pthread_join( t[i], NULL );
    wine_nx_open_files( &now, &most ); assert( now == before );
    printf( "%d places; %d opens, copies and closes as the model; 8 threads at once leave none behind\n", PLACES, 300000 );
}
