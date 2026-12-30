/* The buttons in port/card/YARG/YARG.wine-nx.txt, read by the runtime's own code. */
#include <assert.h>
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include "input_profile.h"
#include "../src/pad_play.h"
int main( int argc, char **argv )
{
    static const struct { int source; unsigned int key; } want[] = {
        {0,'1'},{1,'5'},{3,0xba},{2,8},{5,'3'},{7,'4'},{4,'2'},{6,'1'},{8,13},{9,8},{10,0},
        {12,0x26},{13,0x28},{14,0x25},{15,0x27} };
    static const struct { int x, y; unsigned int key; } stick[] = {
        {0,32000,0x26},{0,-32000,0x28},{-32000,0,0x25},{32000,0,0x27},
        /* leaning to a side: only the stronger direction */
        {15000,28000,0x26},{-15000,-28000,0x28},{-28000,15000,0x25},{28000,-15000,0x27} };
    struct input_profile profile;
    struct launcher_kv kv;
    struct input_output out;
    assert( argc == 2 );
    input_profile_defaults( &profile, 1 );
    assert( launcher_kv_load( &kv, argv[1] ) && kv.size );
    input_profile_apply( &profile, &kv );
    assert( profile.mode == INPUT_KEYBOARD_MOUSE );
    for (unsigned int i = 0; i < sizeof(want) / sizeof(*want); i++)
    {
        struct input_pad raw = { input_sources[want[i].source].button, {0} };
        input_map_keys( &profile, &raw, &out );
        for (unsigned int k = 0; k < 256; k++)
            assert( !!(out.keys[k / 64] >> (k % 64) & 1) == (k && k == want[i].key) );
        assert( !out.buttons );
    }
    for (unsigned int i = 0; i < 8; i++)
    {
        struct input_pad raw = { 0, { stick[i].x, stick[i].y, 0, 0 } };
        input_map_keys( &profile, &raw, &out );
        for (unsigned int k = 0; k < 256; k++)
            assert( !!(out.keys[k / 64] >> (k % 64) & 1) == (k == stick[i].key) );
    }
    {   /* a click of the right stick is the mouse's left button and no key */
        struct input_pad raw = { input_sources[11].button, {0} };
        input_map_keys( &profile, &raw, &out );
        assert( out.buttons == 1 && !out.keys[0] && !out.keys[1] && !out.keys[2] && !out.keys[3] );
    }
    {   /* playing: the right stick shakes the whammy key and moves nothing; the pointer is asked for */
        const uint64_t ms = 1000000, w = 1ull << (0xba % 64);
        struct pad_play play = {0};
        struct input_pad raw = { input_sources[11].button | input_sources[6].button, { 0, 0, 30000, 0 } };
        unsigned int changes = 0; int last = 0;
        for (uint64_t t = 1; t < 1000; t += 8)
        {
            assert( !pad_play_pointer( &play, raw.buttons, t * ms ) );
            pad_play_map( &play, &profile, &raw, &out, t * ms );
            int down = !!(out.keys[2] & w);
            assert( t > 1 || down );  /* at once */
            changes += down != last; last = down;
            assert( !out.buttons && !out.mouse_x && !out.mouse_y && out.keys[0] >> '1' & 1 );
            assert( !pad_play_arrow( &play, 0, t * ms ) );
        }
        assert( changes == 10 );
        raw = (struct input_pad){ 0, { 0 } };
        pad_play_map( &play, &profile, &raw, &out, 1000 * ms ); assert( !out.keys[2] );
        assert( pad_play_arrow( &play, 1, 1000 * ms ) && pad_play_arrow( &play, 0, 2400 * ms ) && !pad_play_arrow( &play, 0, 2600 * ms ) );
        /* a short press, and one with another button, change nothing; a long one does, once */
        pad_play_pointer( &play, 1 << 4, 3000 * ms ); pad_play_pointer( &play, 0, 3600 * ms );
        pad_play_pointer( &play, 1 << 4, 3700 * ms ); assert( !pad_play_pointer( &play, 1 << 4, 4300 * ms ) );
        pad_play_pointer( &play, 1 << 4 | 1 << 11, 4350 * ms ); assert( !pad_play_pointer( &play, 1 << 4, 4500 * ms ) );
        assert( pad_play_pointer( &play, 1 << 4, 5200 * ms ) && pad_play_pointer( &play, 1 << 4, 9000 * ms ) );
        assert( pad_play_arrow( &play, 0, 9000 * ms ) );
        raw = (struct input_pad){ input_sources[11].button, { 0, 0, 30000, -20000 } };
        pad_play_map( &play, &profile, &raw, &out, 9001 * ms );
        assert( out.buttons == 1 && out.mouse_x == 30000 && out.mouse_y == -20000 && !out.keys[2] );
        pad_play_pointer( &play, 0, 9100 * ms ); pad_play_pointer( &play, 1 << 4, 9200 * ms );
        assert( !pad_play_pointer( &play, 1 << 4, 9950 * ms ) );
    }
    puts( "every button and the left stick give the right key, and only that" );
}
