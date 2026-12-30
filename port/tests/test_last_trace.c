/* Several threads note calls and blocks as the runtime and FEX's JIT do; the result goes to a file for read-last.py. */
#include <assert.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include "../src/last_trace.h"
extern struct trace yarg_nx2_trace;
void *yarg_nx2_trace_thread( unsigned int tid, void *teb );
unsigned int yarg_nx2_trace_enter( unsigned int kind, const void *target, unsigned long long arg );
void yarg_nx2_trace_leave( unsigned int number );
void yarg_nx2_trace_code( const void *host, unsigned int size, unsigned long long rip, unsigned int guest );
static const unsigned char program[600] = { 0x55, 0x48 };

static void *run( void *arg )
{
    unsigned int tid = (unsigned int)(uintptr_t)arg, i, j, outer, number;
    struct trace_thread *t;

    assert( !yarg_nx2_trace_enter( 1, 0, 0 ) );  /* before it has a place */
    yarg_nx2_trace_leave( 0 );
    t = yarg_nx2_trace_thread( tid, &tid );
    assert( t == yarg_nx2_trace_thread( tid, &tid ) );
    if (tid >= 4 * TRACE_THREADS) return NULL;
    for (i = 0; i < 1000; i++) { t->block[t->blocks & 127] = 0x50000000 + i * 64; t->blocks++; t->place = 0x50000000 + i * 64 + 8; }
    for (j = 0; j < 16; j++) t->regs[j] = tid * 100 + j;
    outer = yarg_nx2_trace_enter( 2u << 28 | 7, program, 1 );
    for (i = 0; i < 300; i++) { number = yarg_nx2_trace_enter( 1u << 28 | i, program, i ); if (i < 299) yarg_nx2_trace_leave( number ); }
    yarg_nx2_trace_leave( outer );               /* long overwritten: must change nothing */
    assert( t->calls == 301 && t->call[300 % TRACE_CALLS].ticks == TRACE_INSIDE );
    for (i = 0; i < TRACE_CALLS; i++) assert( (t->call[i].ticks == TRACE_INSIDE) == (i == 300 % TRACE_CALLS) );
    if (tid == 8) yarg_nx2_trace_leave( number );
    return NULL;
}

int main( int argc, char **argv )
{
    pthread_t threads[TRACE_THREADS];
    unsigned int i;
    FILE *file;

    for (i = 0; i < TRACE_THREADS - 1; i++) pthread_create( &threads[i], NULL, run, (void *)(uintptr_t)(4 * i + 4) );
    for (i = 0; i < TRACE_THREADS - 1; i++) pthread_join( threads[i], NULL );
    for (i = 0; i < 20; i++) { pthread_create( &threads[0], NULL, run, (void *)(uintptr_t)(4 * TRACE_THREADS + 4 * i) ); pthread_join( threads[0], NULL ); }
    for (i = 0; i < 3000; i++) yarg_nx2_trace_code( (void *)(uintptr_t)(0x50000000 + (i % 1000) * 64), 64, (uintptr_t)program, i & 1 ? 600 : 10 );
    yarg_nx2_trace.magic = TRACE_MAGIC; yarg_nx2_trace.size = sizeof(yarg_nx2_trace);
    if (argc > 1) { file = fopen( argv[1], "wb" ); assert( fwrite( &yarg_nx2_trace, sizeof(yarg_nx2_trace), 1, file ) == 1 ); fclose( file ); }
    puts( "last trace: passed" );
    return 0;
}
