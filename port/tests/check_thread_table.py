"""Every thread of a program with 170 Windows threads can be paused.  check_thread_table.py <autorun> [table size]"""
import re, subprocess, sys, tempfile, pathlib
src = (pathlib.Path(sys.argv[1]) / 'horizon-wine/source/thread_profile.c').read_text()
size = sys.argv[2] if len(sys.argv) > 2 else re.search(r'#define NX_PROF_MAX_THREADS\s+(\d+)', src)[1]
def function(sig):
    s = src.index(sig); return src[s:src.index('\n}\n', s) + 3]
code = r'''
#include <assert.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define NX_PROF_MAX_THREADS ''' + size + r'''
#define YARG_NX2
typedef uint32_t Handle; typedef int32_t s32; typedef uint64_t u64;
#define R_FAILED(r) ((r) != 0)
#define CUR_THREAD_HANDLE 0
struct horizon_stop_state { int word; };
struct nx_prof_thread { Handle handle; unsigned int tid; char kind; s32 core; int fixed; char name[32]; uint64_t teb, last_ticks, balance_ticks; struct horizon_stop_state stop; };
static struct nx_prof_thread registry[NX_PROF_MAX_THREADS];
static pthread_mutex_t registry_mutex = PTHREAD_MUTEX_INITIALIZER;
static int affinity_fixed; static Handle current; static int full;
__thread struct horizon_stop_state *horizon_stop_self;
static Handle threadGetCurHandle(void) { return current; }
static int svcGetThreadCoreMask(s32 *c, u64 *m, Handle h) { (void)h; *c = 0; *m = 1; return 0; }
static uint64_t thread_ticks(Handle h) { return h; }
static void offload_thread_locked(struct nx_prof_thread *t) { (void)t; }
static void wine_nx_runtime_trace(const char *m) { (void)m; full++; }
''' + function('void wine_nx_thread_register(') + function('static struct nx_prof_thread *windows_thread_locked(') + r'''
int main(void) {
    unsigned int i, missing = 0;
    for (i = 1; i <= 170; i++) {
        current = 2 * i;     wine_nx_thread_register('s', 4 * i, (void *)(uintptr_t)(i << 12));
        current = 2 * i + 1; wine_nx_thread_register('w', 4 * i, (void *)(uintptr_t)(i << 12));
    }
    for (i = 1; i <= 170; i++) if (!windows_thread_locked((void *)(uintptr_t)(i << 12), 4 * i)) { if (!missing++) printf("first thread that cannot be paused: %u\n", 4 * i); }
    printf("table of %d: %u of 170 threads cannot be paused\n", NX_PROF_MAX_THREADS, missing);
    return !!missing;
}
'''
with tempfile.TemporaryDirectory() as d:
    c = pathlib.Path(d) / 't.c'; c.write_text(code)
    subprocess.run(['gcc', '-std=gnu11', '-Wall', '-fsanitize=address,undefined', str(c), '-o', d + '/t'], check=True)
    sys.exit(subprocess.run([d + '/t']).returncode)
