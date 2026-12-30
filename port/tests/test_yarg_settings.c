/* YARG's settings are changed once, and only the two. */
#include <assert.h>
#include "../src/yarg_settings.c"
static void put( const char *path, const char *text ) { FILE *f = fopen( path, "wb" ); fputs( text, f ); fclose( f ); }
static int is( const char *path, const char *text )
{
    char have[4096] = ""; FILE *f = fopen( path, "rb" ); size_t n = f ? fread( have, 1, 4095, f ) : 0;
    if (f) fclose( f );
    return n == strlen( text ) && !strcmp( have, text );
}
int main( void )
{
    const char *s = "gs.json", *d = "gs.done";
    remove( s ); remove( d );
    assert( yarg_nx2_fast_settings( s, d ) == -1 && !fopen( d, "rb" ) );  /* tried again next time */
    put( s, "{\r\n  \"ShowTime\": true,\r\n  \"EnableNormalization\": true,\r\n  \"VSync\": true,\r\n  \"LowQuality\": false,\r\n  \"X\": false\r\n}" );
    assert( yarg_nx2_fast_settings( s, d ) == 2 );
    assert( is( s, "{\r\n  \"ShowTime\": true,\r\n  \"EnableNormalization\": false,\r\n  \"VSync\": true,\r\n  \"LowQuality\": true,\r\n  \"X\": false\r\n}" ) );
    put( s, "{\"EnableNormalization\":true}" );
    assert( yarg_nx2_fast_settings( s, d ) == -2 && is( s, "{\"EnableNormalization\":true}" ) );  /* the player's choice */
    remove( d );
    assert( yarg_nx2_fast_settings( s, d ) == 1 && is( s, "{\"EnableNormalization\":false}" ) );
    remove( d ); put( s, "" ); assert( yarg_nx2_fast_settings( s, d ) == -1 && is( s, "" ) );
    put( s, "{\"LowQuality\"" ); assert( yarg_nx2_fast_settings( s, d ) == 0 && is( s, "{\"LowQuality\"" ) );
    remove( d ); put( s, "{\"VenueFpsCap\": 60, \"FpsCap\": 60, \"DisableBloom\": false,\"DisableFilmGrain\": true}" );
    assert( yarg_nx2_light_background( s, d ) == 2 && is( s, "{\"VenueFpsCap\": 30, \"FpsCap\": 60, \"DisableBloom\": true,\"DisableFilmGrain\": true}" ) );
    remove( d ); put( s, "{\"VocalMonitoring\": 0.7,\"X\": 0.7}" );
    assert( yarg_nx2_no_echo( s, d ) == 1 && is( s, "{\"VocalMonitoring\": 0.0,\"X\": 0.7}" ) );
    remove( d ); put( s, "{\"UseWhammyFx\": true,\"X\": true}" );
    assert( yarg_nx2_no_whammy_sound( s, d ) == 1 && is( s, "{\"UseWhammyFx\": false,\"X\": true}" ) );
    put( s, "{\"UseWhammyFx\": true}" ); assert( yarg_nx2_no_whammy_sound( s, d ) == -2 && is( s, "{\"UseWhammyFx\": true}" ) );
    remove( d ); put( s, "{\"VocalMonitoring\": 0.75}" ); yarg_nx2_no_echo( s, d );
    assert( is( s, "{\"VocalMonitoring\": 0.75}" ) );
    remove( s ); remove( d );
    {   /* players: each guitar player once, whatever a name holds */
        const char *p = "gp.json";
        #define A "{\r\n    \"Id\": \"11111111-aaaa-4bbb-8ccc-000000000001\",\r\n    \"Name\": \"x\\\"Id\\\": } {\",\r\n    \"GameMode\": 0,\r\n    \"CurrentModifiers\": "
        #define B "{\"Id\":\"11111111-aaaa-4bbb-8ccc-000000000002\",\"GameMode\":5,\"CurrentModifiers\":0}"
        #define C "{\"Id\":\"11111111-aaaa-4bbb-8ccc-000000000003\",\"GameMode\":0,\"CurrentModifiers\":"
        remove( p ); remove( d );
        assert( yarg_nx2_auto_strum( p, d ) == -1 && !fopen( d, "rb" ) );
        put( p, "[" A "0\r\n  }," B "," C "2}]" );
        assert( yarg_nx2_auto_strum( p, d ) == 1 && is( p, "[" A "4\r\n  }," B "," C "2}]" ) );
        put( p, "[" A "0\r\n  }," B "," C "0}]" );  /* turned off by the player */
        assert( yarg_nx2_auto_strum( p, d ) == 0 && is( p, "[" A "0\r\n  }," B "," C "0}]" ) );
        remove( d );
        put( p, "[" A "32\r\n  }," C "2048}]" );
        assert( yarg_nx2_auto_strum( p, d ) == 2 && is( p, "[" A "36\r\n  }," C "2052}]" ) );
        remove( d ); put( p, "[]" ); assert( !yarg_nx2_auto_strum( p, d ) && is( p, "[]" ) );
        put( p, "[" A ); assert( !yarg_nx2_auto_strum( p, d ) && is( p, "[" A ) );
        remove( p ); remove( d );
    }
    puts( "game settings: right ones changed, once" );
    return 0;
}
