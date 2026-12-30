/* The controller for playing YARG. The right stick is the whammy bar; the pointer belongs to
 * the touchscreen, and holding the left stick in lends it to the right stick (docked, there is
 * no touchscreen). */
#ifndef YARG_NX2_PAD_PLAY_H
#define YARG_NX2_PAD_PLAY_H
#include <stdint.h>
#include <string.h>
#include "input_profile.h"

#define PAD_PLAY_STICKL     (1ull << 4)
#define PAD_PLAY_WHAMMY     0xba          /* YARG's whammy key */
#define PAD_PLAY_HOLD_NS    700000000ull  /* to switch the pointer */
#define PAD_PLAY_WHAMMY_NS  100000000ull  /* YARG counts whammy for 0.25 s after each change of the key */
#define PAD_PLAY_SHOW_NS    1500000000ull /* the arrow stays this long after a touch */

struct pad_play
{
    int pointer, switched;
    uint64_t pressed, whammy, touched;
};

/* Whether the right stick has the pointer. */
static inline int pad_play_pointer( struct pad_play *play, uint64_t buttons, uint64_t now )
{
    if (buttons != PAD_PLAY_STICKL) { play->pressed = 0; if (!(buttons & PAD_PLAY_STICKL)) play->switched = 0; }
    else if (!play->pressed) play->pressed = now;
    else if (!play->switched && now - play->pressed >= PAD_PLAY_HOLD_NS)
    {
        play->pointer = !play->pointer;
        play->switched = 1;
    }
    return play->pointer;
}

/* Whether to draw the arrow. */
static inline int pad_play_arrow( struct pad_play *play, int touching, uint64_t now )
{
    if (touching) play->touched = now;
    return play->pointer || (play->touched && now - play->touched < PAD_PLAY_SHOW_NS);
}

static inline void pad_play_map( struct pad_play *play, const struct input_profile *profile,
                                 const struct input_pad *raw, struct input_output *out, uint64_t now )
{
    const uint64_t bit = 1ull << (PAD_PLAY_WHAMMY % 64);
    struct input_pad pad = *raw;

    if (play->pointer) pad.axis[2] = pad.axis[3] = 0;
    input_map_keys( profile, &pad, out );
    out->mouse_x = play->pointer ? raw->axis[2] : 0;
    out->mouse_y = play->pointer ? raw->axis[3] : 0;
    if (!play->pointer) out->buttons = 0;
    if (!(out->keys[PAD_PLAY_WHAMMY / 64] & bit)) play->whammy = 0;
    else
    {
        /* Held, a key changes once. Pressed again and again, it is a bar being shaken. */
        if (!play->whammy) play->whammy = now;
        if ((now - play->whammy) / PAD_PLAY_WHAMMY_NS & 1) out->keys[PAD_PLAY_WHAMMY / 64] &= ~bit;
    }
}
#endif
