/* Unity's boot.config: turns off the background (incremental) garbage collector.
 *
 * It reads the program's memory while the other threads run and may free that
 * memory. On Windows it catches the CPU fault and starts over; the Switch gives
 * programs no faults, so the game would end. With a time slice of 0 the collector
 * stops the threads first. The file keeps its size: only the digits change. */
#ifndef YARG_NX2_BOOT_CONFIG_H
#define YARG_NX2_BOOT_CONFIG_H

#include <stdio.h>
#include <string.h>

/* 1 changed, 0 nothing to change, -1 not there or not writable. */
static int boot_config_stop_background_gc( const char *path )
{
    static const char key[] = "gc-max-time-slice=";
    char text[4096], *at, *end;
    int changed = 0, failed;
    size_t size;
    FILE *file = fopen( path, "r+b" );

    if (!file) return -1;
    size = fread( text, 1, sizeof(text) - 1, file );
    text[size] = 0;
    for (at = text; (at = strstr( at, key )); at = end)
    {
        const int whole_line = at == text || at[-1] == '\n';

        end = at + sizeof(key) - 1;
        for (; *end >= '0' && *end <= '9'; end++)
        {
            if (!whole_line || *end == '0') continue;
            *end = '0';
            changed = 1;
        }
    }
    failed = changed && (fseek( file, 0, SEEK_SET ) || fwrite( text, 1, size, file ) != size);
    if (fclose( file )) failed = 1;
    return failed ? -1 : changed;
}

#endif
