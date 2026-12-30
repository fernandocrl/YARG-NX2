/* What the time of a picture goes to: how far apart pictures come, and what the game waits for.
 * One place holds it (FRAME_TIMES_HERE, in win32u's vulkan.c); a line every ten seconds shows it. */
#ifndef YARG_NX2_FRAME_TIMES_H
#define YARG_NX2_FRAME_TIMES_H
#include <stdint.h>
#include <stdio.h>
#include <time.h>

enum { WAIT_GPU, WAIT_ACQUIRE, WAIT_PRESENT, WAIT_KINDS };
struct frame_times
{
    uint64_t waited[WAIT_KINDS];     /* ns */
    uint64_t last, longest;
    uint32_t pictures, apart[4];     /* up to 1, 2 and 3 refreshes of the screen apart, and more */
};
#ifdef FRAME_TIMES_HERE
struct frame_times yarg_nx2_frame_times;
#else
extern struct frame_times yarg_nx2_frame_times __attribute__((weak));
#endif

static inline uint64_t frame_now( void )
{
    struct timespec ts;
    clock_gettime( CLOCK_MONOTONIC, &ts );
    return ts.tv_sec * 1000000000ull + ts.tv_nsec;
}

static inline void frame_waited( int kind, uint64_t since )
{
    if (&yarg_nx2_frame_times) __atomic_add_fetch( &yarg_nx2_frame_times.waited[kind], frame_now() - since, __ATOMIC_RELAXED );
}

/* One thread at a time presents. */
static inline void frame_shown( struct frame_times *t, uint64_t now )
{
    const uint64_t apart = now - t->last;

    if (t->last)
    {
        /* A quarter of a refresh more still counts as in time. */
        __atomic_add_fetch( &t->apart[apart < 20800000 ? 0 : apart < 37500000 ? 1 : apart < 54200000 ? 2 : 3], 1, __ATOMIC_RELAXED );
        if (apart > __atomic_load_n( &t->longest, __ATOMIC_RELAXED )) __atomic_store_n( &t->longest, apart, __ATOMIC_RELAXED );
    }
    t->last = now;
    __atomic_add_fetch( &t->pictures, 1, __ATOMIC_RELAXED );
}

/* Takes what came since the last call. 0 where no picture was shown. */
static inline int frame_line( struct frame_times *t, char *line, size_t size )
{
    const uint32_t pictures = __atomic_exchange_n( &t->pictures, 0, __ATOMIC_RELAXED );
    uint32_t apart[4];
    double wait[WAIT_KINDS];
    int i;

    for (i = 0; i < 4; i++) apart[i] = __atomic_exchange_n( &t->apart[i], 0, __ATOMIC_RELAXED );
    for (i = 0; i < WAIT_KINDS; i++) wait[i] = __atomic_exchange_n( &t->waited[i], 0, __ATOMIC_RELAXED ) / 1e6 / (pictures ? pictures : 1);
    const uint64_t longest = __atomic_exchange_n( &t->longest, 0, __ATOMIC_RELAXED );
    if (!pictures) return 0;
    snprintf( line, size, "[YARG] %u pictures: %u in time, %u one late, %u two late, %u later, longest %.0f ms; waits for each: "
              "GPU %.1f ms, next image %.1f ms, showing %.1f ms", pictures, apart[0], apart[1], apart[2], apart[3], longest / 1e6,
              wait[WAIT_GPU], wait[WAIT_ACQUIRE], wait[WAIT_PRESENT] );
    return 1;
}
#endif
