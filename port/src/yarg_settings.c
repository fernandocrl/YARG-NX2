/* Settings of YARG that the port changes once; what the player sets later stays. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct wanted { const char *name, *from, *to; };
static const struct wanted wanted[] =
{
    /* Decodes each whole song a second time, to level its loudness: a core for a minute or more. */
    { "\"EnableNormalization\"", "true", "false" },
    { "\"LowQuality\"", "false", "true" },
};
/* The stage behind the notes, drawn half as often and without the glow. */
static const struct wanted background[] =
{
    { "\"VenueFpsCap\"", "60", "30" },
    { "\"DisableBloom\"", "false", "true" },
    { "\"DisableFilmGrain\"", "false", "true" },
};

/* A singer's own voice from the console's loudspeakers: it comes late, and into the microphone again. */
static const struct wanted echo[] = { { "\"VocalMonitoring\"", "0.7", "0.0" } };

/* YARG shifts the pitch of the guitar, bass and rhythm tracks all the time, by nothing until somebody
 * uses the whammy bar: a transform of 2048 points, eight times over, on two copies of each. */
static const struct wanted whammy[] = { { "\"UseWhammyFx\"", "true", "false" } };

static char *read_text( const char *path, size_t *size )
{
    FILE *file = fopen( path, "rb" );
    char *text = NULL;
    long end;

    if (!file) return NULL;
    if (!fseek( file, 0, SEEK_END ) && (end = ftell( file )) > 0 && end <= 1 << 20 && !fseek( file, 0, SEEK_SET ) &&
        (text = malloc( end + 1 )))
    {
        if (fread( text, 1, end, file ) != (size_t)end) { free( text ); text = NULL; }
        else text[*size = end] = 0;
    }
    fclose( file );
    return text;
}

/* The old file goes only once the new one is whole. */
static int write_text( const char *path, const char *text, size_t size )
{
    size_t length = strlen( path ) + 8;
    char *next = malloc( length );
    int written = 0;
    FILE *file;

    if (next && snprintf( next, length, "%s.new", path ) && (file = fopen( next, "wb" )))
    {
        written = fwrite( text, 1, size, file ) == size;
        written &= !fclose( file );
        if (written && (remove( path ) || rename( next, path ))) written = 0;
    }
    free( next );
    return written;
}

/* Puts "with" in place of the "length" bytes at "at". */
static int replace( char **text, size_t *size, size_t at, size_t length, const char *with )
{
    const size_t added = strlen( with );
    char *grown = malloc( *size - length + added + 1 );

    if (!grown) return 0;
    memcpy( grown, *text, at );
    memcpy( grown + at, with, added );
    memcpy( grown + at + added, *text + at + length, *size - at - length + 1 );
    free( *text );
    *text = grown;
    *size += added - length;
    return 1;
}

/* How many were changed; -1 not possible, -2 done in an earlier run. */
static int change( const struct wanted *wanted, size_t count, const char *settings, const char *done )
{
    int changed = 0;
    size_t size, i;
    FILE *file;
    char *text;

    if ((file = fopen( done, "rb" ))) { fclose( file ); return -2; }
    if (!(text = read_text( settings, &size ))) return -1;  /* the game has not made it yet */
    for (i = 0; i < count; i++)
    {
        const size_t from = strlen( wanted[i].from );
        char *at = strstr( text, wanted[i].name );

        if (!at) continue;
        at += strlen( wanted[i].name );
        at += strspn( at, " \t:" );
        if (!strncmp( at, wanted[i].from, from ) && !strchr( "0123456789.eE", at[from] ? at[from] : ' ' )) changed += replace( &text, &size, at - text, from, wanted[i].to );
    }
    if (changed && !write_text( settings, text, size )) changed = -1;
    free( text );
    if (changed >= 0 && (file = fopen( done, "wb" )))
    {
        fputs( "Delete this file to have YARG's settings changed for speed again.\n", file );
        fclose( file );
    }
    return changed;
}

int yarg_nx2_fast_settings( const char *settings, const char *done )
{
    return change( wanted, sizeof(wanted) / sizeof(*wanted), settings, done );
}

int yarg_nx2_light_background( const char *settings, const char *done )
{
    return change( background, sizeof(background) / sizeof(*background), settings, done );
}

int yarg_nx2_no_echo( const char *settings, const char *done )
{
    return change( echo, 1, settings, done );
}

int yarg_nx2_no_whammy_sound( const char *settings, const char *done )
{
    return change( whammy, 1, settings, done );
}

/* The value of a player's own field, between "from" and "to"; the names in it cannot be mistaken
 * for it, as a quote inside a name is written \". */
static char *field( char *from, const char *to, const char *name )
{
    char *at = strstr( from, name );

    if (!at || at >= to) return NULL;
    at += strlen( name );
    return at + strspn( at, " \t:" );
}

/* Gives each guitar player YARG's own modifier "All Taps", with which a fret alone plays a note:
 * a controller has no strum bar. Once for each player; "done" lists them. How many were changed. */
int yarg_nx2_auto_strum( const char *profiles, const char *done )
{
    size_t size, seen_size = 0, at;
    char *text = read_text( profiles, &size ), *seen = read_text( done, &seen_size ), ids[64 * 40] = "";
    int changed = 0, depth = 0, quoted = 0;
    size_t start = 0;
    FILE *file;

    if (!text) { free( seen ); return -1; }
    for (at = 0; at < size; at++)
    {
        const char c = text[at];

        if (quoted) { if (c == '\\' && at + 1 < size) at++; else if (c == '"') quoted = 0; continue; }
        if (c == '"') quoted = 1;
        else if (c == '{' && !depth++) start = at;
        else if (c == '}' && depth && !--depth)
        {
            char id[40] = "", *value, *end = text + at, *mode = field( text + start, end, "\"GameMode\"" );
            unsigned long modifiers;

            if (!(value = field( text + start, end, "\"Id\"" )) || sscanf( value, "\"%38[0-9a-fA-F-]\"", id ) != 1) continue;
            if (!mode || *mode != '0' || (seen && strstr( seen, id )) || strstr( ids, id )) continue;
            if (!(value = field( text + start, end, "\"CurrentModifiers\"" )) || *value < '0' || *value > '9') continue;
            if (strlen( ids ) + strlen( id ) + 2 > sizeof(ids)) break;
            modifiers = strtoul( value, &end, 10 );
            if (!(modifiers & 31))  /* no other choice of strums, hammer-ons and taps */
            {
                char number[24];
                const size_t length = end - value, before = size;

                snprintf( number, sizeof(number), "%lu", modifiers | 4 );
                if (!replace( &text, &size, value - text, length, number )) break;
                at += size - before;
                changed++;
            }
            strcat( strcat( ids, id ), "\n" );
        }
    }
    if (changed && !write_text( profiles, text, size )) changed = -1;
    if (changed >= 0 && *ids && (file = fopen( done, "ab" ))) { fputs( ids, file ); fclose( file ); }
    free( text );
    free( seen );
    return changed;
}
