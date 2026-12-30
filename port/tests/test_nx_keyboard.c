/* src/nx_keyboard.c with a made-up console keyboard: text, nothing, cancelled, broken. */
#include <assert.h>
#include <stdlib.h>
#include "../src/nx_keyboard.c"
static _Atomic int floating; void yarg_nx2_floating_keyboard( void ) { floating++; } void wine_nx_runtime_trace( const char *l ) { puts( l ); }
Result answer; const char *said;
static const char *got( void )
{
    static char out[400]; char *p = out; unsigned c, i; uint64_t now = 0; for (i = 0; i < 100000 && yarg_nx2_keyboard_busy( ~0ull ); i++) { if ((c = yarg_nx2_keyboard_next( now += 30000000 ))) p += sprintf( p, c < 32 || c > 126 ? "<%x>" : "%c", c ); svcSleepThread( 10000 ); } *p = 0; return out;
}
static const char *type( Result rc, const char *text ) { answer = rc; said = text; assert( yarg_nx2_keyboard_start() ); assert( yarg_nx2_keyboard_busy( 0 ) ); return got(); }
int main( void )
{
    assert( !yarg_nx2_keyboard_busy( ~0ull ) && !yarg_nx2_keyboard_next( 5 ) );
    assert( !strcmp( type( 0, "Joji - Run" ), "<1>Joji - Run<d>" ) );
    assert( !strcmp( type( 0, "S\xc3\xa3o" ), "<1>S<e3>o<d>" ) );
    assert( !strcmp( type( 0, "" ), "<1><8><d>" ) );
    assert( !strcmp( type( MAKERESULT( Module_Libnx, LibnxError_LibAppletBadExit ), "x" ), "<d>" ) );
    char big[101]; memset( big, 'a', 100 ); big[100] = 0; assert( strlen( type( 0, big ) ) == 3 + 64 + 3 );
    assert( !floating && !strcmp( type( 7, "x" ), "" ) ); threadWaitForExit( &keyboard_thread );
    assert( floating == 1 && !yarg_nx2_keyboard_start() );
    puts( "console keyboard ok" ); return 0;
}
