/* A kaiHEN plugin that saves what YARG's threads did last (port/src/last_trace.h).
 * YARG's runtime starts it; flags/manual.flag keeps it from starting with the console. It reads
 * the game's data through kaiHEN's ro:dmnt every 20 ms and once more when the game stops, writes
 * that to the card, lets go of the game and ends. Of the game it writes one word: "helper". */
#include <stddef.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <kaihen.h>
#include <kaihen/plugin.h>
#include "../src/last_trace.h"

u32 __nx_applet_type = AppletType_None;
size_t __nx_heap_size = 0x200000;
void __appInit(void) {}
void __appExit(void) {}

static struct trace copy __attribute__((aligned(4096)));
static struct trace_request request;
static FsFileSystem card;
static char report[2048];

static void say( const char *format, ... )
{
    size_t length = strlen( report );
    va_list args;

    va_start( args, format );
    vsnprintf( report + length, sizeof(report) - length, format, args );
    va_end( args );
}

static Result save( const char *suffix, const void *data, size_t size )
{
    char path[FS_MAX_PATH] = "";
    FsFile file;
    size_t at, part;
    Result rc;

    snprintf( path, sizeof(path), "%s%s", request.output, suffix );
    fsFsDeleteFile( &card, path );
    if (R_FAILED( rc = fsFsCreateFile( &card, path, size, 0 ) )) return rc;
    if (R_FAILED( rc = fsFsOpenFile( &card, path, FsOpenMode_Write, &file ) )) return rc;
    for (at = 0; at < size && R_SUCCEEDED( rc ); at += part)
    {
        part = size - at < 0x40000 ? size - at : 0x40000;
        rc = fsFileWrite( &file, at, (const char *)data + at, part, FsWriteOption_None );
    }
    if (R_SUCCEEDED( rc )) rc = fsFileFlush( &file );
    fsFileClose( &file );
    return rc;
}

static Result read_request( void )
{
    FsFile file;
    u64 got = 0;
    Result rc = fsFsOpenFile( &card, TRACE_REQUEST, FsOpenMode_Read, &file );

    if (R_FAILED( rc )) return rc;
    rc = fsFileRead( &file, 0, &request, sizeof(request), FsReadOption_None, &got );
    fsFileClose( &file );
    if (R_SUCCEEDED( rc ) && (got != sizeof(request) || request.magic != TRACE_MAGIC || request.size != sizeof(copy)))
        rc = MAKERESULT( Module_Libnx, LibnxError_BadInput );
    request.output[sizeof(request.output) - 1] = 0;
    return rc;
}

static void watch( Service *ro, Handle game, u64 pid )
{
    const u32 yes = 1;
    u32 looks = 0, failed = 0;
    int ended = 0;
    u64 now;
    Result rc = kaihenReadApplicationMemory( ro, game, request.address, &copy, sizeof(copy) );

    say( "first look: %#x\n", rc );
    if (R_FAILED( rc ) || copy.magic != TRACE_MAGIC) return;
    rc = kaihenWriteApplicationMemory( ro, game, request.address + offsetof( struct trace, helper ), &yes, sizeof(yes) );
    say( "told the game: %#x\n", rc );
    save( ".txt", report, strlen( report ) );
    while (!ended && !copy.done && failed < 50)
    {
        /* Signalled when the game's state changes, as it does by a crash. */
        rc = svcWaitSynchronizationSingle( game, 20000000 );
        if (R_SUCCEEDED( rc ))
        {
            say( "the game's state changed after %u looks\n", looks );
            if (R_FAILED( svcResetSignal( game ) )) ended = 1;
        }
        if (R_FAILED( pmdmntGetApplicationProcessId( &now ) ) || now != pid) ended = 1;
        rc = kaihenReadApplicationMemory( ro, game, request.address, &copy, sizeof(copy) );
        if (R_FAILED( rc )) { if (!failed++) say( "look %u: %#x\n", looks, rc ); }
        else failed = 0;
        looks++;
    }
    say( "%u looks, the last %#x, ended %d, in good order %u\n", looks, rc, ended, copy.done );
    rc = save( "", &copy, sizeof(copy) );
    say( "saved: %#x\n", rc );
}

int main( void )
{
    Handle ready, game = INVALID_HANDLE;
    Service ro;
    u64 pid = 0;
    Result rc = pluginRuntimeInitialize( &ready );

    if (R_FAILED( rc )) return rc;
    rc = fsInitialize();
    if (R_SUCCEEDED( rc )) rc = fsOpenSdCardFileSystem( &card );
    svcSignalEvent( ready );
    if (R_SUCCEEDED( rc ) && R_SUCCEEDED( read_request() ))
    {
        rc = pmdmntInitialize();
        say( "process list: %#x\n", rc );
        if (R_SUCCEEDED( rc ))
        {
            rc = pmdmntGetApplicationProcessId( &pid );
            say( "game: %#x\n", rc );
            if (R_SUCCEEDED( rc )) { rc = kaihenOpenProcessMemoryService( &ro ); say( "memory service: %#x\n", rc ); }
            if (R_SUCCEEDED( rc ))
            {
                rc = kaihenGetApplicationProcess( &ro, pid, &game );
                say( "its process: %#x\n", rc );
                if (R_SUCCEEDED( rc ))
                {
                    watch( &ro, game, pid );
                    /* The game's memory stays taken until this handle closes. */
                    svcCloseHandle( game );
                }
                serviceClose( &ro );
            }
            pmdmntExit();
        }
        save( ".txt", report, strlen( report ) );
        fsFsClose( &card );
    }
    fsExit();
    pluginRuntimeExit();
    return 0;
}
