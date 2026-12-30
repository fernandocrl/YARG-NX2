/* The console's own keyboard for a text field of the program. It hands back a finished text,
 * which is then typed into the field in place of what was there. */
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <switch.h>

extern void wine_nx_runtime_trace( const char *line );
extern void yarg_nx2_floating_keyboard( void );  /* runtime.c: the one drawn over the program */

#define TYPE_GAP_NS   60000000ull   /* around the text, which comes at once */
#define TYPE_AFTER_NS 400000000ull   /* the buttons that closed the keyboard are not the program's */

enum { KEYBOARD_NONE, KEYBOARD_UP, KEYBOARD_TYPING };

static pthread_mutex_t keyboard_lock = PTHREAD_MUTEX_INITIALIZER;
static int keyboard_state, keyboard_failed;
static uint16_t typed[80];       /* 1: select all, 8: Backspace, 13: Enter, or a character */
static unsigned int typed_count, typed_at;
static uint64_t typed_due, busy_until;
static Thread keyboard_thread;
static int keyboard_started;

static void add( uint16_t c )
{
    if (typed_count < sizeof(typed) / sizeof(*typed)) typed[typed_count++] = c;
}

/* What to type for a UTF-8 text, or for none: only Enter, which leaves the field as it is. */
static void compose( const char *text )
{
    unsigned int length = 0;

    typed_count = typed_at = 0;
    if (text)
    {
        add( 1 );
        if (!*text) add( 8 );
        while (*text && length++ < 64)
        {
            uint32_t code;
            ssize_t units = decode_utf8( &code, (const uint8_t *)text );

            if (units <= 0) break;
            text += units;
            if (code >= 32 && code < 0x10000) add( code );
        }
    }
    add( 13 );
}

static void keyboard_main( void *arg )
{
    static char text[512];
    const uint64_t start = armTicksToNs( armGetSystemTick() );
    SwkbdConfig config;
    char line[80];
    uint64_t now;
    Result rc;

    (void)arg;
    text[0] = 0;
    if (R_SUCCEEDED( rc = swkbdCreate( &config, 0 ) ))
    {
        swkbdConfigMakePresetDefault( &config );
        swkbdConfigSetStringLenMax( &config, 64 );
        rc = swkbdShow( &config, text, sizeof(text) );
        swkbdClose( &config );
    }
    now = armTicksToNs( armGetSystemTick() );
    snprintf( line, sizeof(line), "[KEYBOARD] the console's: %#x after %u ms", rc, (unsigned)((now - start) / 1000000) );
    wine_nx_runtime_trace( line );
    pthread_mutex_lock( &keyboard_lock );
    if (R_FAILED( rc ) && rc != MAKERESULT( Module_Libnx, LibnxError_LibAppletBadExit ))
    {
        keyboard_failed = 1;
        keyboard_state = KEYBOARD_NONE;
    }
    else
    {
        compose( R_SUCCEEDED( rc ) ? text : NULL );
        typed_due = now + 200000000ull;
        busy_until = now + TYPE_AFTER_NS;
        keyboard_state = KEYBOARD_TYPING;
    }
    rc = keyboard_failed;
    pthread_mutex_unlock( &keyboard_lock );
    if (rc) yarg_nx2_floating_keyboard();
}

/* 0 when it cannot be used. */
int yarg_nx2_keyboard_start( void )
{
    int usable;

    pthread_mutex_lock( &keyboard_lock );
    if (keyboard_state == KEYBOARD_NONE && !keyboard_failed)
    {
        if (keyboard_started) { threadWaitForExit( &keyboard_thread ); threadClose( &keyboard_thread ); keyboard_started = 0; }
        if (R_FAILED( threadCreate( &keyboard_thread, keyboard_main, NULL, NULL, 0x10000, 0x2c, -2 ) )) keyboard_failed = 1;
        else if (R_FAILED( threadStart( &keyboard_thread ) )) { threadClose( &keyboard_thread ); keyboard_failed = 1; }
        else { keyboard_started = 1; keyboard_state = KEYBOARD_UP; }
    }
    usable = !keyboard_failed;
    pthread_mutex_unlock( &keyboard_lock );
    return usable;
}

/* Whether the controller and the screen are the keyboard's. */
int yarg_nx2_keyboard_busy( uint64_t now )
{
    int busy;

    pthread_mutex_lock( &keyboard_lock );
    busy = keyboard_state != KEYBOARD_NONE || now < busy_until;
    pthread_mutex_unlock( &keyboard_lock );
    return busy;
}

/* The next to type, or 0. */
unsigned int yarg_nx2_keyboard_next( uint64_t now )
{
    unsigned int next = 0;

    pthread_mutex_lock( &keyboard_lock );
    if (keyboard_state == KEYBOARD_TYPING && now >= typed_due)
    {
        if (typed_at < typed_count) next = typed[typed_at++];
        if (typed_at >= typed_count) keyboard_state = KEYBOARD_NONE;
        if (typed_at >= typed_count || next < 32 || typed[typed_at] < 32) typed_due = now + TYPE_GAP_NS;
    }
    pthread_mutex_unlock( &keyboard_lock );
    return next;
}
