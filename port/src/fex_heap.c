/* The memory FEX's translator asks for, kept off the lock that every other native
 * allocation takes. With some 130 of the game's threads translating at once, newlib's one
 * lock and its search for a fitting piece left them all queueing. Pieces of a size are
 * kept in lists here, 16 sets of them, and are never given back to newlib. */
#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "fex_heap.h"

#define SHARDS 16
#define STEPS 4                         /* sizes in each doubling */
#define FIRST_SHIFT 5                   /* 32 bytes, the header included */
#define LAST_SHIFT 17                   /* up to 128 KB */
#define CLASSES ((LAST_SHIFT - FIRST_SHIFT) * STEPS + 1)
#define SLAB (256u * 1024)
#define LARGE 0xffffffffu

struct piece
{
    size_t size;                        /* what was asked for */
    uint32_t class;
    uint32_t mark;
};
_Static_assert( sizeof(struct piece) == 16, "pieces are aligned to 16 bytes" );
#define MARK 0x46455848u

struct shard
{
    pthread_mutex_t lock;
    void *free[CLASSES];
    char *slab;
    size_t left;
} __attribute__((aligned(64)));

#define S1 { .lock = PTHREAD_MUTEX_INITIALIZER }
#define S4 S1, S1, S1, S1
static struct shard shards[SHARDS] = { S4, S4, S4, S4 };
static unsigned int next_shard;
static __thread unsigned int my_shard;
unsigned long long yarg_nx2_fex_heap_bytes;

static size_t class_size( unsigned int class )
{
    size_t base = (size_t)1 << (FIRST_SHIFT + class / STEPS);
    return (base + base / STEPS * (class % STEPS) + 15) & ~(size_t)15;
}

static unsigned int class_of( size_t total )
{
    unsigned int shift, class;

    if (total <= (1u << FIRST_SHIFT)) return 0;
    shift = 63 - __builtin_clzll( total );
    class = (shift - FIRST_SHIFT) * STEPS;
    while (class_size( class ) < total) class++;
    return class;
}

static struct shard *get_shard(void)
{
    if (!my_shard) my_shard = __atomic_fetch_add( &next_shard, 1, __ATOMIC_RELAXED ) % SHARDS + 1;
    return &shards[my_shard - 1];
}

void *yarg_nx2_fex_malloc( size_t size, int zero )
{
    struct piece *piece = NULL;
    unsigned int class;
    size_t total;

    if (size > SIZE_MAX - sizeof(*piece) - 15) return NULL;
    total = size + sizeof(*piece);
    if (total > ((size_t)1 << LAST_SHIFT))
    {
        class = LARGE;
        piece = zero ? calloc( 1, total ) : malloc( total );
    }
    else
    {
        struct shard *shard = get_shard();
        size_t bytes;

        class = class_of( total );
        bytes = class_size( class );
        pthread_mutex_lock( &shard->lock );
        if ((piece = shard->free[class])) memcpy( &shard->free[class], piece + 1, sizeof(void *) );
        else
        {
            if (shard->left < bytes)
            {
                /* What is left of the last slab goes to the lists it fits. */
                while (shard->left >= class_size( 0 ))
                {
                    unsigned int fit = class_of( shard->left );
                    if (class_size( fit ) > shard->left) fit--;
                    memcpy( (struct piece *)shard->slab + 1, &shard->free[fit], sizeof(void *) );
                    shard->free[fit] = shard->slab;
                    shard->slab += class_size( fit );
                    shard->left -= class_size( fit );
                }
                shard->left = 0;
                if ((shard->slab = malloc( SLAB )))
                {
                    shard->left = SLAB;
                    __atomic_fetch_add( &yarg_nx2_fex_heap_bytes, SLAB, __ATOMIC_RELAXED );
                }
            }
            if (shard->left >= bytes)
            {
                piece = (struct piece *)shard->slab;
                shard->slab += bytes;
                shard->left -= bytes;
            }
        }
        pthread_mutex_unlock( &shard->lock );
        if (piece && zero) memset( piece + 1, 0, size );
    }
    if (!piece) return NULL;
    piece->size = size;
    piece->class = class;
    piece->mark = MARK;
    return piece + 1;
}

void yarg_nx2_fex_free( void *pointer )
{
    struct piece *piece = pointer ? (struct piece *)pointer - 1 : NULL;
    struct shard *shard;

    if (!pointer) return;
    if (piece->mark != MARK) return;    /* not from here, or freed before: leave it */
    piece->mark = 0;
    if (piece->class == LARGE) { free( piece ); return; }
    shard = get_shard();
    pthread_mutex_lock( &shard->lock );
    memcpy( pointer, &shard->free[piece->class], sizeof(void *) );
    shard->free[piece->class] = piece;
    pthread_mutex_unlock( &shard->lock );
}

void *yarg_nx2_fex_realloc( void *pointer, size_t size )
{
    struct piece *piece = pointer ? (struct piece *)pointer - 1 : NULL;
    void *result;

    if (!pointer) return yarg_nx2_fex_malloc( size, 0 );
    if (piece->mark != MARK) return NULL;
    if (piece->class != LARGE && size <= class_size( piece->class ) - sizeof(*piece))
    {
        piece->size = size;
        return pointer;
    }
    if (!(result = yarg_nx2_fex_malloc( size, 0 ))) return NULL;
    memcpy( result, pointer, size < piece->size ? size : piece->size );
    yarg_nx2_fex_free( pointer );
    return result;
}
