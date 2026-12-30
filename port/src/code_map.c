#include "code_map.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <pthread.h>
#ifndef CODE_MAP_TEST
#include <switch.h>
extern void yarg_nx2_trace_code( const void *host, unsigned int size, unsigned long long rip, unsigned int guest );
#endif

/* What FEX puts behind a block (JITCodeTail in CPUBackend.h). */
struct tail { uint64_t size, rip, guest_size; uint32_t entries, entries_offset; };
struct record { uint64_t host, rip; uint32_t host_size; uint16_t guest_size, saved; }; /* then `saved` bytes */

#define ROOM (1u << 20)
#define MOST_BYTES 256  /* of code that the program made itself; the rest is in its files */

static unsigned char buffers[2][ROOM] __attribute__((aligned(4096)));
static unsigned int filling, used;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static int running;
unsigned int yarg_nx2_code_map_lost;

void yarg_nx2_note_code( const void *rx, const void *rw, size_t size, size_t room )
{
    struct record record;
    struct tail tail;
    uint32_t offset;

    /* Smaller ones change a jump in a block that is there already. */
    if (!__atomic_load_n( &running, __ATOMIC_RELAXED ) || size < 32) return;
    memcpy( &offset, rw, sizeof(offset) );
    if (offset < 16 || offset > room || room - offset < sizeof(tail)) return;
    memcpy( &tail, (const char *)rw + offset, sizeof(tail) );
    if (tail.size < offset + sizeof(tail) || tail.size > room || !tail.rip || tail.guest_size > 0x100000) return;
    record.host = (uintptr_t)rx;
    record.rip = tail.rip;
    record.host_size = tail.size;
    record.guest_size = tail.guest_size > 0xffff ? 0xffff : tail.guest_size;
    record.saved = tail.rip >> 32 ? 0 : tail.guest_size < MOST_BYTES ? tail.guest_size : MOST_BYTES;
    pthread_mutex_lock( &lock );
#ifndef CODE_MAP_TEST
    yarg_nx2_trace_code( rx, record.host_size, record.rip, record.guest_size );
#endif
    if (used + sizeof(record) + record.saved <= ROOM)
    {
        memcpy( buffers[filling] + used, &record, sizeof(record) );
        if (record.saved) memcpy( buffers[filling] + used + sizeof(record), (const void *)(uintptr_t)tail.rip, record.saved );
        used += sizeof(record) + record.saved;
    }
    else yarg_nx2_code_map_lost++;
    pthread_mutex_unlock( &lock );
}

static const void *take( unsigned int *size )
{
    const void *data;

    pthread_mutex_lock( &lock );
    data = buffers[filling];
    *size = used;
    filling ^= 1;
    used = 0;
    pthread_mutex_unlock( &lock );
    return data;
}

#ifndef CODE_MAP_TEST
extern void wine_nx_runtime_trace( const char *msg );
extern int wine_nx_image_at( void *address, void **base, char *name, size_t size ) __attribute__((weak));
static Thread thread;
static FsFile file;

/* Names each file of the program that code came from, once, with its place in memory. */
static void name_images( const unsigned char *data, unsigned int size )
{
    static uint32_t seen[8192];  /* megabytes looked at */
    static void *bases[256];
    static unsigned int count;
    struct record record;

    for (; size >= sizeof(record); data += sizeof(record) + record.saved, size -= sizeof(record) + record.saved)
    {
        char name[64] = "", line[160];
        void *base = NULL;
        uint32_t part;
        unsigned int i;

        memcpy( &record, data, sizeof(record) );
        part = record.rip >> 20;
        if (!(record.rip >> 32) || seen[part % 8192] == part) continue;
        seen[part % 8192] = part;
        if (!&wine_nx_image_at || !wine_nx_image_at( (void *)(uintptr_t)record.rip, &base, name, sizeof(name) )) continue;
        for (i = 0; i < count && bases[i] != base; i++);
        if (i < count || count == 256) continue;
        bases[count++] = base;
        snprintf( line, sizeof(line), "[YARG] code of %s at %p", name[0] ? name : "the program", base );
        wine_nx_runtime_trace( line );
    }
}

static void saver( void *arg )
{
    const s64 step = 4 * 1024 * 1024;
    s64 at = 0, length = 0;
    Result rc = 0;

    (void)arg;
    while (__atomic_load_n( &running, __ATOMIC_RELAXED ) && R_SUCCEEDED( rc ))
    {
        unsigned int size;
        const void *data = take( &size );

        if (size)
        {
            /* The size is on the card before the data: the program can end at any moment. */
            if (at + size > length)
            {
                length = at + size + step;
                if (R_SUCCEEDED( rc = fsFileSetSize( &file, length ) )) fsFileFlush( &file );
            }
            if (R_SUCCEEDED( rc )) rc = fsFileWrite( &file, at, data, size, FsWriteOption_None );
            at += size;
            name_images( data, size );
        }
        svcSleepThread( 10000000 );
    }
    if (R_FAILED( rc )) wine_nx_runtime_trace( "[YARG] the map of the translated code cannot be written" );
    __atomic_store_n( &running, 0, __ATOMIC_RELAXED );
}

void yarg_nx2_code_map_start( const char *path )
{
    FsFileSystem *card = fsdevGetDeviceFileSystem( "sdmc" );
    char name[FS_MAX_PATH] = "";

    strncpy( name, path, sizeof(name) - 1 );
    if (!card || running) return;
    fsFsDeleteFile( card, name );
    if (R_FAILED( fsFsCreateFile( card, name, 0, 0 ) ) ||
        R_FAILED( fsFsOpenFile( card, name, FsOpenMode_Write | FsOpenMode_Append, &file ) ))
    {
        wine_nx_runtime_trace( "[YARG] no map of the translated code" );
        return;
    }
    running = 1;
    if (R_FAILED( threadCreate( &thread, saver, NULL, NULL, 0x4000, 0x3a, -2 ) )) running = 0;
    else if (R_FAILED( threadStart( &thread ) )) { running = 0; threadClose( &thread ); }
    if (!running) fsFileClose( &file );
    wine_nx_runtime_trace( running ? "[YARG] saving a map of the translated code" : "[YARG] no thread for the map" );
}

void yarg_nx2_code_map_stop( void )
{
    if (!thread.handle) return;
    __atomic_store_n( &running, 0, __ATOMIC_RELAXED );
    if (R_FAILED( waitSingle( waiterForThread( &thread ), 3000000000ULL ) )) return;
    threadClose( &thread );
    fsFileClose( &file );
}
#endif
