/* When the console's faster CPU mode helps: only to load. It slows the graphics chip to its lowest,
 * and in test 35 nearly every scene drew as many pictures or more at the usual speeds. */
#ifndef YARG_NX2_CPU_BOOST_H
#define YARG_NX2_CPU_BOOST_H
#include <stdint.h>

#define BOOST_WINDOW  1000000000ull
#define BOOST_LOADING 5.0    /* pictures a second below which nothing is played */

struct cpu_boost
{
    int started, loading;
    unsigned int from;       /* pictures at the window's start */
    uint64_t since;
};

/* Called several times a second. Whether the faster mode is to be on. */
static inline int boost_step( struct cpu_boost *b, unsigned int presents, uint64_t now )
{
    if (b->started && now - b->since < BOOST_WINDOW) return b->loading;
    /* The program starts by loading. */
    b->loading = !b->started || (presents - b->from) * 1e9 / (now - b->since) < BOOST_LOADING;
    b->started = 1;
    b->from = presents;
    b->since = now;
    return b->loading;
}
#endif
