/* Writes the console's latest error reports, as far as they say where a program stopped, to
 * sdmc:/switch/yarg-nx2/logs/crash-reports.txt. It only reads: it changes and sends nothing. */
#include <stdlib.h>
#include <sys/stat.h>
#include <switch.h>
#include "report.h"

#define OUTPUT "sdmc:/switch/yarg-nx2/logs/crash-reports.txt"
#define LATEST 12

struct report_id { u8 bytes[0x14]; };
struct report_info
{
    u32 type;
    struct report_id id;
    u8 meta[0x20];
    u32 flags[2];
    s64 time, network_time, size;
    u64 reserved[3];
};
struct report_list { u32 count, pad; struct report_info reports[50]; };
_Static_assert( sizeof(struct report_info) == 0x70, "report info" );
_Static_assert( sizeof(struct report_list) == 0x15e8, "report list" );

static FILE *out;

static void say( const char *text, Result rc )
{
    printf( "%s: %#x\n", text, rc );
    consoleUpdate( NULL );
    if (out) { fprintf( out, "%s: %#x\n", text, rc ); fflush( out ); }
}

static Result open_object( Service *from, u32 command, Service *object )
{
    return serviceDispatch( from, command, .out_num_objects = 1, .out_objects = object );
}

static void read_report( Service *session, const struct report_info *info )
{
    Service report;
    s64 size = 0;
    u32 got = 0;
    u8 *data = NULL;
    Result rc = open_object( session, 0, &report );

    if (R_FAILED( rc )) { say( "  cannot open a reader", rc ); return; }
    if (R_FAILED( rc = serviceDispatchIn( &report, 0, info->id ) )) say( "  cannot open it", rc );
    else
    {
        if (R_FAILED( rc = serviceDispatchOut( &report, 5, size ) )) { say( "  cannot get its size", rc ); size = info->size; }
        if (size <= 0 || size > 4 * 1024 * 1024) size = 512 * 1024;
        if ((data = malloc( size )))
        {
            rc = serviceDispatchOut( &report, 1, got,
                                     .buffer_attrs = { SfBufferAttr_HipcMapAlias | SfBufferAttr_Out },
                                     .buffers = { { data, size } } );
            if (R_FAILED( rc )) say( "  cannot read it", rc );
            else report_write( data, got < size ? got : size, out );
            free( data );
        }
        serviceDispatch( &report, 4 );
    }
    serviceClose( &report );
}

static int newest_first( const void *a, const void *b )
{
    s64 x = ((const struct report_info *)a)->time, y = ((const struct report_info *)b)->time;
    return x < y ? 1 : x > y ? -1 : 0;
}

static unsigned int read_reports( void )
{
    static struct report_list list;
    Service session, manager;
    unsigned int i, count = 0;
    Result rc;

    say( "asking for the error reports; if this stays here, close the tool", 0 );
    if (R_FAILED( rc = smGetService( &session, "erpt:r" ) )) { say( "the console does not give them", rc ); return 0; }
    if (R_FAILED( rc = open_object( &session, 1, &manager ) )) say( "cannot open the list", rc );
    else
    {
        /* 2: those shown to the user and the others. */
        for (u32 type = 2; type <= 2; type--)
        {
            memset( &list, 0, sizeof(list) );
            rc = serviceDispatchIn( &manager, 0, type,
                                    .buffer_attrs = { SfBufferAttr_HipcMapAlias | SfBufferAttr_Out },
                                    .buffers = { { &list, sizeof(list) } } );
            say( "list", rc );
            if (R_SUCCEEDED( rc ) && list.count) break;
        }
        count = list.count < 50 ? list.count : 50;
        fprintf( out, "%u reports\n", list.count );
        qsort( list.reports, count, sizeof(*list.reports), newest_first );
        for (i = 0; i < count && i < LATEST; i++)
        {
            fprintf( out, "\nreport %u: type %u, time %lld, %lld bytes\n", i + 1, list.reports[i].type,
                     (long long)list.reports[i].time, (long long)list.reports[i].size );
            read_report( &session, &list.reports[i] );
            printf( "report %u of %u read\n", i + 1, count < LATEST ? count : LATEST );
            consoleUpdate( NULL );
        }
        serviceClose( &manager );
    }
    serviceClose( &session );
    return count;
}

int main( void )
{
    PadState pad;
    unsigned int count = 0;

    consoleInit( NULL );
    padConfigureInput( 1, HidNpadStyleSet_NpadStandard );
    padInitializeDefault( &pad );
    printf( "YARG crash reader\n\n" );
    mkdir( "sdmc:/switch/yarg-nx2", 0777 );
    mkdir( "sdmc:/switch/yarg-nx2/logs", 0777 );
    if (!(out = fopen( OUTPUT, "w" ))) printf( "cannot write " OUTPUT "\n" );
    else
    {
        count = read_reports();
        fprintf( out, "end\n" );
        fclose( out );
        printf( "\n%u reports found. Send the file\n" OUTPUT "\n", count );
    }
    printf( "\nPress + to close.\n" );
    while (appletMainLoop())
    {
        padUpdate( &pad );
        if (padGetButtonsDown( &pad ) & HidNpadButton_Plus) break;
        consoleUpdate( NULL );
    }
    consoleExit( NULL );
    return 0;
}
