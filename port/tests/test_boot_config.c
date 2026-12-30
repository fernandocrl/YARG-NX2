#include <assert.h>
#include "../src/boot_config.h"
static void check( const char *path, const char *in, const char *out, int result )
{
    char text[8192]; size_t size; FILE *f = fopen( path, "wb" );
    fwrite( in, 1, strlen( in ), f ); fclose( f );
    assert( boot_config_stop_background_gc( path ) == result );
    f = fopen( path, "rb" ); size = fread( text, 1, sizeof(text) - 1, f ); text[size] = 0; fclose( f );
    assert( !strcmp( text, out ) );
}
int main( int argc, char **argv )
{
    static char big[8000], big_out[8000];
    const char *p = argv[1];
    assert( argc > 2 );
    check( p, "a=1\r\ngc-max-time-slice=3\r\nb=3\r\n", "a=1\r\ngc-max-time-slice=0\r\nb=3\r\n", 1 );
    check( p, "gc-max-time-slice=13", "gc-max-time-slice=00", 1 );
    check( p, "gc-max-time-slice=0\n", "gc-max-time-slice=0\n", 0 );
    check( p, "x-gc-max-time-slice=3\n", "x-gc-max-time-slice=3\n", 0 );
    check( p, "gc-max-time-slice=\nz=3", "gc-max-time-slice=\nz=3", 0 );
    check( p, "", "", 0 );
    memset( big, 'x', sizeof(big) - 1 ); memcpy( big, "gc-max-time-slice=3\n", 20 );
    memcpy( big_out, big, sizeof(big) ); big_out[18] = '0';
    check( p, big, big_out, 1 );
    assert( boot_config_stop_background_gc( "/nonexistent/boot.config" ) == -1 );
    /* A copy of the game's own file. */
    assert( boot_config_stop_background_gc( argv[2] ) == 1 && !boot_config_stop_background_gc( argv[2] ) );
    puts( "boot.config: only the collector's time slice changes" );
    return 0;
}
