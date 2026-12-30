/* The driver's allocator keeps what it is given back, and render passes are checked. */
#include "../src/vk_keep.c"
#include "../src/last_trace.c"
#include <assert.h>
static char said[8][400]; static int lines;
void wine_nx_runtime_trace( const char *msg ) { snprintf( said[lines++ % 8], 400, "%s", msg ); puts( msg ); }

static void *churn( void *arg )
{
    unsigned int seed = (uintptr_t)arg, i;
    void *held[64] = { 0 };
    for (i = 0; i < 200000; i++)
    {
        unsigned int n = rand_r( &seed ) % 64, size = 1 + rand_r( &seed ) % (i % 100 ? 9000 : 2000000);
        if (rand_r( &seed ) % 8) { yarg_nx2_keep_free( NULL, held[n] ); held[n] = yarg_nx2_keep_alloc( NULL, size, 8 << rand_r( &seed ) % 4, 1 ); }
        else held[n] = yarg_nx2_keep_realloc( NULL, held[n], size, 16, 1 );
        assert( held[n] ); memset( held[n], n, size < 64 ? size : 64 );
        if (!(i % 16)) { yarg_nx2_keep_made( KEEP_IMAGE, (uintptr_t)held[n], NULL, 0, 0 ); yarg_nx2_keep_gone( KEEP_IMAGE, (uintptr_t)held[n] ); }
    }
    for (i = 0; i < 64; i++) yarg_nx2_keep_free( NULL, held[i] );
    return NULL;
}
static uint64_t record( unsigned int kind, uint64_t part, size_t size, int fill )
{
    void *memory = yarg_nx2_keep_alloc( NULL, size, 8, 1 );
    memset( memory, fill, size );
    yarg_nx2_keep_made( kind, (uintptr_t)memory, &part, 1, 0 );
    return (uintptr_t)memory;
}
int main( void )
{
    static uint8_t commands[8192];
    uint64_t begin[8] = { 43 }, image, view, frame, pass, other;
    struct trace_pass *t = yarg_nx2_trace.pass;
    pthread_t threads[6];
    unsigned int i;

    yarg_nx2_trace_thread( 100, NULL );
    yarg_nx2_trace.helper = 1;
    image = record( KEEP_IMAGE, 0, 3008, 1 ); view = record( KEEP_VIEW, image, 300, 2 );
    frame = record( KEEP_FRAMEBUFFER, view, 120, 3 ); pass = record( KEEP_PASS, 0, 500, 4 );
    begin[2] = pass; begin[3] = frame;
    yarg_nx2_keep_begin( commands, begin );
    assert( !lines && t[0].inside && t[0].ready && t[0].tid == 100 && t[0].count == 1 && t[0].target[0].image == image );
    assert( t[0].target[0].image_bytes[3007] == 1 && !t[0].target[0].image_bytes[4095] && t[0].target[0].view_bytes[9] == 2 && t[0].pass_bytes[5] == 4 );
    yarg_nx2_keep_begun(); assert( !t[0].inside );
    /* The image goes; its record stays as it was and its address is not given again. */
    yarg_nx2_keep_gone( KEEP_IMAGE, image ); yarg_nx2_keep_free( NULL, (void *)image );
    for (i = 0; i < 2000; i++) { other = (uintptr_t)yarg_nx2_keep_alloc( NULL, 3008, 8, 1 ); assert( other != image ); yarg_nx2_keep_free( NULL, (void *)other ); }
    assert( ((uint8_t *)image)[100] == 1 );
    yarg_nx2_keep_begin( commands, begin ); assert( lines == 1 && strstr( said[0], "RELEASED" ) && t[1].target[0].image_state == 2 ); yarg_nx2_keep_begun();
    /* The same address for a newer view. */
    yarg_nx2_keep_made( KEEP_IMAGE, image, NULL, 0, 0 ); yarg_nx2_keep_gone( KEEP_VIEW, view ); yarg_nx2_keep_made( KEEP_VIEW, view, &image, 1, 0 );
    yarg_nx2_keep_begin( commands, begin ); assert( lines == 2 && strstr( said[1], "REPLACED" ) ); yarg_nx2_keep_begun();
    begin[3] = 0; yarg_nx2_keep_begin( commands, begin ); assert( strstr( said[2], "NONE" ) ); yarg_nx2_keep_begun();
    begin[3] = 0x1234560; yarg_nx2_keep_begin( commands, begin ); assert( strstr( said[3], "UNKNOWN" ) );  /* stays inside */
    yarg_nx2_keep_made( KEEP_VIEW, 0, NULL, 0, -2 ); assert( strstr( said[4], "not made" ) );
    for (i = 0; i < 6; i++) pthread_create( &threads[i], NULL, churn, (void *)(uintptr_t)(i + 1) );
    for (i = 0; i < 6; i++) pthread_join( threads[i], NULL );
    assert( waiting_bytes <= WAITING_BYTES && last - first <= WAITING );
    /* Many textures: the live ones are still known. */
    for (i = 1; i <= 20000; i++) yarg_nx2_keep_made( KEEP_IMAGE, 0x100000000 + i * 3040ull, NULL, 0, 0 );
    for (i = 1; i <= 20000; i++) assert( find( KEEP_IMAGE, 0x100000000 + i * 3040ull, 0 )->live );
    puts( "vk_keep: all passed" );
    return 0;
}
