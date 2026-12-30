/* As much of the console's library as test_nx_keyboard.c needs. */
#include <pthread.h>
#include <string.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>
typedef unsigned Result; typedef pthread_t Thread; typedef struct { int x; } SwkbdConfig;
#define R_FAILED(r) ((r) != 0)
#define R_SUCCEEDED(r) ((r) == 0)
#define MAKERESULT(m, d) ((m) | (d) << 9)
enum { Module_Libnx = 345, LibnxError_LibAppletBadExit = 30 };
extern Result answer; extern const char *said;
static inline Result swkbdCreate( SwkbdConfig *c, int n ) { (void)c; (void)n; return 0; } static inline void swkbdClose( SwkbdConfig *c ) { (void)c; }
static inline void swkbdConfigMakePresetDefault( SwkbdConfig *c ) { (void)c; } static inline void swkbdConfigSetStringLenMax( SwkbdConfig *c, unsigned n ) { (void)c; (void)n; }
static inline Result swkbdShow( SwkbdConfig *c, char *o, size_t n ) { (void)c; usleep( 3000 ); if (!answer) strncpy( o, said, n - 1 ); return answer; }
static inline uint64_t armGetSystemTick( void ) { return 1; } static inline uint64_t armTicksToNs( uint64_t t ) { return t; } static inline void svcSleepThread( long n ) { usleep( n / 1000 ); }
static void (*thread_entry)( void * ); static inline void *thread_run( void *a ) { thread_entry( a ); return NULL; }
static inline Result threadCreate( Thread *t, void (*f)( void * ), void *a, void *s, size_t n, int p, int c ) { (void)t; (void)a; (void)s; (void)n; (void)p; (void)c; thread_entry = f; return 0; }
static inline Result threadStart( Thread *t ) { return pthread_create( t, NULL, thread_run, NULL ); } static inline void threadWaitForExit( Thread *t ) { pthread_join( *t, NULL ); } static inline void threadClose( Thread *t ) { (void)t; }
static inline ssize_t decode_utf8( uint32_t *o, const uint8_t *s ) { if (*s < 128) { *o = *s; return *s != 0; } if ((*s & 0xe0) == 0xc0) { *o = (*s & 31) << 6 | (s[1] & 63); return 2; } return -1; }
