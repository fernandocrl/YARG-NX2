#include <assert.h>
#include <string.h>
#define FRAME_TIMES_HERE
#include "../src/frame_times.h"
int main(void)
{
    struct frame_times *t = &yarg_nx2_frame_times; char line[300]; uint64_t now = 1000, since;
    assert( !frame_line( t, line, sizeof(line) ) );
    frame_shown( t, now );
    for (int i = 0; i < 5; i++) frame_shown( t, now += 16666667 );
    for (int i = 0; i < 3; i++) frame_shown( t, now += 33333333 );
    frame_shown( t, now += 50000000 ); frame_shown( t, now += 120000000 );
    __atomic_add_fetch( &t->waited[WAIT_ACQUIRE], 22000000, __ATOMIC_RELAXED );
    assert( frame_line( t, line, sizeof(line) ) ); puts( line );
    assert( strstr( line, "11 pictures: 5 in time, 3 one late, 1 two late, 1 later, longest 120 ms" ) && strstr( line, "GPU 0.0 ms, next image 2.0 ms" ) );
    assert( !frame_line( t, line, sizeof(line) ) );
    since = frame_now(); struct timespec w = { 0, 5000000 }; nanosleep( &w, 0 ); frame_waited( WAIT_GPU, since );
    assert( t->waited[WAIT_GPU] >= 5000000 && t->waited[WAIT_GPU] < 100000000 ); puts( "frame times ok" ); return 0;
}
