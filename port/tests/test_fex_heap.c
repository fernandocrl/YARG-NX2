/* Eight threads allocate, resize and free pieces, some freed by another thread, and check
 * alignment, contents, zeroing and that no two pieces overlap. */
#include <assert.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include "../src/fex_heap.c"

#define SLOTS 4096
static struct { pthread_mutex_t lock; unsigned char *p; size_t size; unsigned char fill; } slots[SLOTS];

static size_t pick( unsigned int *seed )
{
    size_t top = (size_t)1 << (rand_r( seed ) % 19);
    return 1 + rand_r( seed ) % top;
}
static void check( int i )
{
    for (size_t k = 0; k < slots[i].size; k++) assert( slots[i].p[k] == slots[i].fill );
}
static void *run( void *arg )
{
    unsigned int seed = (unsigned int)(uintptr_t)arg;
    for (int n = 0; n < 150000; n++)
    {
        int i = rand_r( &seed ) % SLOTS;
        pthread_mutex_lock( &slots[i].lock );
        if (!slots[i].p)
        {
            int zero = rand_r( &seed ) & 1;
            size_t size = pick( &seed );
            unsigned char *p = yarg_nx2_fex_malloc( size, zero );
            assert( p && !((uintptr_t)p & 15) );
            if (zero) for (size_t k = 0; k < size; k++) assert( !p[k] );
            slots[i].p = p; slots[i].size = size; slots[i].fill = rand_r( &seed );
            memset( p, slots[i].fill, size );
        }
        else
        {
            check( i );
            if (rand_r( &seed ) % 3) { yarg_nx2_fex_free( slots[i].p ); slots[i].p = NULL; }
            else
            {
                size_t size = pick( &seed ), old = slots[i].size;
                slots[i].p = yarg_nx2_fex_realloc( slots[i].p, size );
                assert( slots[i].p );
                slots[i].size = size < old ? size : old;
                check( i );
                slots[i].size = size;
                memset( slots[i].p, slots[i].fill, size );
            }
        }
        pthread_mutex_unlock( &slots[i].lock );
    }
    return NULL;
}
int main(void)
{
    pthread_t t[8];
    for (unsigned int c = 0; c < CLASSES; c++)
    {
        assert( !(class_size( c ) & 15) && (!c || class_size( c ) >= class_size( c - 1 )) );
        assert( class_size( class_of( class_size( c ) ) ) == class_size( c ) );
    }
    for (size_t n = 1; n <= (1u << LAST_SHIFT); n++) { unsigned int c = class_of( n ); assert( c < CLASSES && class_size( c ) >= n ); }
    assert( !yarg_nx2_fex_malloc( SIZE_MAX - 4, 0 ) );
    yarg_nx2_fex_free( NULL );
    for (int i = 0; i < SLOTS; i++) pthread_mutex_init( &slots[i].lock, NULL );
    for (long i = 0; i < 8; i++) pthread_create( &t[i], NULL, run, (void *)(i + 1) );
    for (int i = 0; i < 8; i++) pthread_join( t[i], NULL );
    printf( "translator memory: 1200000 steps on 8 threads, no piece damaged, %llu MB kept\n", yarg_nx2_fex_heap_bytes >> 20 );
    return 0;
}
