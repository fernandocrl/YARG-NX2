/* Released Vulkan records stay readable for a while, and what a render pass draws into is checked. */
#pragma once
#include <stddef.h>
#include <stdint.h>
enum { KEEP_IMAGE = 1, KEEP_VIEW, KEEP_FRAMEBUFFER, KEEP_PASS };
void *yarg_nx2_keep_alloc( void *user, size_t size, size_t align, int scope );
void *yarg_nx2_keep_realloc( void *user, void *old, size_t size, size_t align, int scope );
void yarg_nx2_keep_free( void *user, void *memory );
void yarg_nx2_keep_made( unsigned int kind, uint64_t handle, const uint64_t *parts, unsigned int count, int result );
void yarg_nx2_keep_gone( unsigned int kind, uint64_t handle );
void yarg_nx2_keep_begin( const void *commands, const void *begin );
void yarg_nx2_keep_begun( void );
