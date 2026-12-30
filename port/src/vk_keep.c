/* Unity's second frame starts a render pass in which the driver died. The driver frees the records of
 * images, views and framebuffers at once and follows the pointers in them unchecked, so one that the
 * game still names is read from freed memory. As the driver's allocator this lets go of memory late:
 * an old record still holds what it did, and its address is not soon given to a new one. */
#include "vk_keep.h"
#include "last_trace.h"
#include <malloc.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define WAITING 32768                /* a power of two */
#define WAITING_BYTES (48u << 20)
#define LARGE (1u << 20)             /* not a record of an object */

extern struct trace yarg_nx2_trace;
extern void wine_nx_runtime_trace( const char *msg );
extern unsigned int yarg_nx2_trace_tid( void );

static pthread_mutex_t free_lock = PTHREAD_MUTEX_INITIALIZER, object_lock = PTHREAD_MUTEX_INITIALIZER;
static void *waiting[WAITING];
static unsigned int first, last;
static size_t waiting_bytes;

void *yarg_nx2_keep_alloc( void *user, size_t size, size_t align, int scope )
{
    (void)user; (void)scope;
    if (!size) return NULL;
    return align <= 16 ? malloc( size ) : memalign( align, size );
}

void yarg_nx2_keep_free( void *user, void *memory )
{
    size_t size;

    (void)user;
    if (!memory) return;
    if ((size = malloc_usable_size( memory )) >= LARGE) { free( memory ); return; }
    pthread_mutex_lock( &free_lock );
    while (last - first == WAITING || (first != last && waiting_bytes + size > WAITING_BYTES))
    {
        void *oldest = waiting[first++ % WAITING];
        waiting_bytes -= malloc_usable_size( oldest );
        free( oldest );
    }
    waiting[last++ % WAITING] = memory;
    waiting_bytes += size;
    pthread_mutex_unlock( &free_lock );
}

void *yarg_nx2_keep_realloc( void *user, void *old, size_t size, size_t align, int scope )
{
    size_t had = old ? malloc_usable_size( old ) : 0;
    void *memory;

    if (!size) { yarg_nx2_keep_free( user, old ); return NULL; }
    if (!(memory = yarg_nx2_keep_alloc( user, size, align, scope ))) return NULL;
    if (old) memcpy( memory, old, had < size ? had : size );
    yarg_nx2_keep_free( user, old );
    return memory;
}

#define OBJECTS 65536                /* a power of two */
#define PROBES 32
struct object { uint64_t handle, parts[TRACE_TARGETS]; uint32_t kind, count, live, number; };
static struct object objects[OBJECTS];
static unsigned int numbers;

static struct object *find( unsigned int kind, uint64_t handle, int make )
{
    unsigned int at = (unsigned int)((handle >> 4) * 0x9e3779b97f4a7c15ull >> 48), i;
    struct object *spare = NULL, *object;

    for (i = 0; i < PROBES; i++)
    {
        object = &objects[(at + i) % OBJECTS];
        if (object->handle == handle && object->kind == kind) return object;
        /* The oldest of those that are gone gives way; a free one is older than any. */
        if (!object->live && (!spare || object->number < spare->number)) spare = object;
    }
    return make ? spare : NULL;
}

void yarg_nx2_keep_made( unsigned int kind, uint64_t handle, const uint64_t *parts, unsigned int count, int result )
{
    static unsigned int failures;
    struct object *object;
    unsigned int i;

    if (result)
    {
        char line[96];
        if (__atomic_add_fetch( &failures, 1, __ATOMIC_RELAXED ) > 20) return;
        snprintf( line, sizeof(line), "[NXVK] an object of kind %u was not made: %d", kind, result );
        wine_nx_runtime_trace( line );
        return;
    }
    pthread_mutex_lock( &object_lock );
    if ((object = find( kind, handle, 1 )))
    {
        object->handle = handle;
        object->kind = kind;
        object->count = count < TRACE_TARGETS ? count : TRACE_TARGETS;
        for (i = 0; i < object->count; i++) object->parts[i] = parts ? parts[i] : 0;
        object->live = 1;
        object->number = ++numbers;
    }
    pthread_mutex_unlock( &object_lock );
}

void yarg_nx2_keep_gone( unsigned int kind, uint64_t handle )
{
    struct object *object;

    if (!handle) return;
    pthread_mutex_lock( &object_lock );
    if ((object = find( kind, handle, 0 ))) { object->live = 0; object->number = ++numbers; }
    pthread_mutex_unlock( &object_lock );
}

/* 1 live, 2 released, 3 never seen, 4 none; a live one's contents go into the trace. */
static uint32_t look( unsigned int kind, uint64_t handle, struct object *found, void *copy, size_t room )
{
    struct object *object;
    uint32_t state = 3;

    memset( found, 0, sizeof(*found) );
    if (yarg_nx2_trace.helper) memset( copy, 0, room );
    if (!handle) return 4;
    pthread_mutex_lock( &object_lock );
    if ((object = find( kind, handle, 0 )))
    {
        *found = *object;
        if ((state = object->live ? 1 : 2) == 1 && yarg_nx2_trace.helper)  /* only the helper reads them */
        {
            size_t size = malloc_usable_size( (void *)(uintptr_t)handle );
            memcpy( copy, (void *)(uintptr_t)handle, size < room ? size : room );
        }
    }
    pthread_mutex_unlock( &object_lock );
    return state;
}

static __thread struct trace_pass *current;

/* begin is a VkRenderPassBeginInfo. */
void yarg_nx2_keep_begin( const void *commands, const void *begin )
{
    static const char *const what[] = { "?", "live", "RELEASED", "UNKNOWN", "NONE" };
    static unsigned int reports;
    struct trace_pass *pass = &yarg_nx2_trace.pass[__atomic_fetch_add( &yarg_nx2_trace.passes, 1, __ATOMIC_RELAXED ) % TRACE_PASSES];
    struct object framebuffer, object;
    unsigned int i, bad, number;

    pass->inside = 1;
    pass->ready = 0;
    pass->tid = yarg_nx2_trace_tid();
    pass->commands = (uintptr_t)commands;
    __asm__ volatile( "" ::: "memory" );
    memcpy( pass->begin, begin, sizeof(pass->begin) );
    if (yarg_nx2_trace.helper) memcpy( pass->command_bytes, commands, sizeof(pass->command_bytes) );
    pass->pass_state = look( KEEP_PASS, pass->begin[2], &object, pass->pass_bytes, sizeof(pass->pass_bytes) );
    pass->framebuffer_state = look( KEEP_FRAMEBUFFER, pass->begin[3], &framebuffer, pass->framebuffer_bytes,
                                    sizeof(pass->framebuffer_bytes) );
    bad = pass->pass_state != 1 || pass->framebuffer_state != 1;
    pass->count = framebuffer.count;
    for (i = 0; i < framebuffer.count; i++)
    {
        struct trace_target *target = &pass->target[i];
        target->view = framebuffer.parts[i];
        target->view_state = look( KEEP_VIEW, target->view, &object, target->view_bytes, sizeof(target->view_bytes) );
        target->image = object.parts[0];
        /* Made anew since: another object at the same address. */
        target->newer = target->view_state == 1 && object.number > framebuffer.number;
        number = object.number;
        target->image_state = look( KEEP_IMAGE, target->image, &object, target->image_bytes, sizeof(target->image_bytes) );
        if (target->image_state == 1 && object.number > number) target->newer |= 2;
        bad |= target->view_state != 1 || target->image_state != 1 || target->newer;
    }
    current = pass;
    __atomic_store_n( &pass->ready, 1, __ATOMIC_RELEASE );
    if (bad && __atomic_add_fetch( &reports, 1, __ATOMIC_RELAXED ) <= 40)
    {
        char line[320];
        int n = snprintf( line, sizeof(line), "[NXVK] render pass %#llx %s, framebuffer %#llx %s:", (unsigned long long)pass->begin[2],
                          what[pass->pass_state], (unsigned long long)pass->begin[3], what[pass->framebuffer_state] );
        for (i = 0; i < framebuffer.count && n < (int)sizeof(line); i++)
            n += snprintf( line + n, sizeof(line) - n, " view %#llx %s%s image %#llx %s;", (unsigned long long)pass->target[i].view,
                           what[pass->target[i].view_state], pass->target[i].newer ? " REPLACED" : "",
                           (unsigned long long)pass->target[i].image, what[pass->target[i].image_state] );
        wine_nx_runtime_trace( line );
    }
}

void yarg_nx2_keep_begun( void )
{
    if (current) { current->ready = 0; __atomic_store_n( &current->inside, 0, __ATOMIC_RELEASE ); }
    current = NULL;
}
