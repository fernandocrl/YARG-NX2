/* The faster CPU is on to load, and only then. */
#include <assert.h>
#include <stdio.h>
#include "../src/cpu_boost.h"
static struct cpu_boost b; static uint64_t now = 1; static double shown; static int on, changes;
static double play( double rate, double seconds )
{
    double on_time = 0; changes = 0;
    for (double t = 0; t < seconds; t += 0.05)
    {
        int want = boost_step( &b, (unsigned)shown, now );
        changes += want != on; on = want; on_time += on * 0.05; shown += rate * 0.05; now += 50000000;
    }
    return on_time;
}
int main(void)
{
    assert( play( 0, 60 ) > 59 );                                    /* the start */
    assert( play( 60, 60 ) < 2.1 && changes == 1 );
    assert( !play( 20, 300 ) && !changes && !play( 10, 60 ) );       /* a slow song is not loading */
    assert( play( 1, 10 ) > 8 && changes == 1 && play( 40, 10 ) < 2.1 && changes == 1 );
    puts( "boost ok" ); return 0;
}
