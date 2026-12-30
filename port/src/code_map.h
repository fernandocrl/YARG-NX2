/* Which of the program's own code each piece of translated code came from, saved as it is made,
 * so that the address in a crash report can be traced back. */
#pragma once
#include <stddef.h>
void yarg_nx2_note_code( const void *rx, const void *rw, size_t size, size_t room );
void yarg_nx2_code_map_start( const char *path );  /* on the card, without "sdmc:" */
void yarg_nx2_code_map_stop( void );
