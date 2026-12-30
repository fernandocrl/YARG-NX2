/* Reads one of the console's error reports (msgpack: a map from field names to values) and
 * writes only what says where a program stopped. All other fields are named, never shown:
 * a report also holds things about the console and its owner. */
#pragma once
#include <stdint.h>
#include <stdio.h>
#include <string.h>

struct report_reader { const uint8_t *at, *end; int bad; };

static const char *const report_shown[] = {
    "ErrorCode", "ProgramId", "AbortFlag", "ApplicationAbortFlag", "SystemAbortFlag", "AbortType", "ThreadName",
    "OccurrenceTimestamp", "OccurrenceTimestampNet", "ElapsedTimeSincePowerOn", "ReportVisibilityFlag",
    "ResultBacktrace", "GeneralRegisterAarch64", "ExceptionInfoAarch64", "StackBacktrace64", "RegisterSetFlag64",
    "StackBacktrace32", "CrashReportFlag", "ExitProcessAbortFlag", "ProgramMappedAddr64", "ProgramMappedAddr32",
};

static uint64_t report_number( struct report_reader *r, unsigned int size )
{
    uint64_t value = 0;
    if ((size_t)(r->end - r->at) < size) { r->bad = 1; r->at = r->end; return 0; }
    while (size--) value = value << 8 | *r->at++;
    return value;
}

/* The kind of the next value: n number, i negative or signed, b bool, s text, d bytes, a array, m map. */
static char report_next( struct report_reader *r, uint64_t *value )
{
    uint8_t tag = (uint8_t)report_number( r, 1 );
    *value = 0;
    if (r->bad) return 0;
    if (tag < 0x80) { *value = tag; return 'n'; }
    if (tag < 0x90) { *value = tag & 15; return 'm'; }
    if (tag < 0xa0) { *value = tag & 15; return 'a'; }
    if (tag < 0xc0) { *value = tag & 31; return 's'; }
    if (tag >= 0xe0) { *value = (uint64_t)(int64_t)(int8_t)tag; return 'i'; }
    switch (tag)
    {
    case 0xc0: return 'n';
    case 0xc2: return 'b';
    case 0xc3: *value = 1; return 'b';
    case 0xc4: case 0xc5: case 0xc6: *value = report_number( r, 1u << (tag - 0xc4) ); return r->bad ? 0 : 'd';
    case 0xcc: case 0xcd: case 0xce: case 0xcf: *value = report_number( r, 1u << (tag - 0xcc) ); return r->bad ? 0 : 'n';
    case 0xd0: *value = (uint64_t)(int64_t)(int8_t)report_number( r, 1 ); return r->bad ? 0 : 'i';
    case 0xd1: *value = (uint64_t)(int64_t)(int16_t)report_number( r, 2 ); return r->bad ? 0 : 'i';
    case 0xd2: *value = (uint64_t)(int64_t)(int32_t)report_number( r, 4 ); return r->bad ? 0 : 'i';
    case 0xd3: *value = report_number( r, 8 ); return r->bad ? 0 : 'i';
    case 0xd9: case 0xda: case 0xdb: *value = report_number( r, 1u << (tag - 0xd9) ); return r->bad ? 0 : 's';
    case 0xdc: case 0xdd: *value = report_number( r, tag == 0xdc ? 2 : 4 ); return r->bad ? 0 : 'a';
    case 0xde: case 0xdf: *value = report_number( r, tag == 0xde ? 2 : 4 ); return r->bad ? 0 : 'm';
    }
    r->bad = 1;
    return 0;
}

static void report_value( struct report_reader *r, FILE *out, int depth )
{
    uint64_t value, i;
    char kind = report_next( r, &value );

    switch (kind)
    {
    case 'n': if (out) fprintf( out, "%#llx", (unsigned long long)value ); break;
    case 'i': if (out) fprintf( out, "%lld", (long long)value ); break;
    case 'b': if (out) fprintf( out, value ? "yes" : "no" ); break;
    case 's': case 'd':
        if (value > (uint64_t)(r->end - r->at)) { r->bad = 1; r->at = r->end; break; }
        if (out && kind == 'd') fprintf( out, "%llu bytes", (unsigned long long)value );
        if (out && kind == 's') for (i = 0; i < value; i++) fputc( r->at[i] >= 32 && r->at[i] < 127 ? r->at[i] : '?', out );
        r->at += value;
        break;
    case 'a': case 'm':
        if (depth > 8) { r->bad = 1; break; }
        if (kind == 'm') value *= 2;
        for (i = 0; i < value && !r->bad; i++)
        {
            if (out && i) fputc( ' ', out );
            report_value( r, out, depth + 1 );
        }
        break;
    }
}

/* Returns the number of fields read. */
static unsigned int report_write( const uint8_t *data, size_t size, FILE *out )
{
    struct report_reader r = { data, data + size, 0 };
    uint64_t fields, length, i;
    unsigned int read = 0, others = 0;
    char names[8192];
    size_t used = 0;

    if (report_next( &r, &fields ) != 'm')
    {
        fprintf( out, "  not the expected format; it starts with" );
        for (i = 0; i < size && i < 32; i++) fprintf( out, " %02x", data[i] );
        fprintf( out, "\n" );
        return 0;
    }
    for (i = 0; i < fields && !r.bad; i++)
    {
        char name[96];
        unsigned int k;
        char kind = report_next( &r, &length );

        if (kind == 's')
        {
            if (length > (uint64_t)(r.end - r.at)) { r.bad = 1; break; }
            k = length < sizeof(name) - 1 ? (unsigned int)length : sizeof(name) - 1;
            memcpy( name, r.at, k );
            name[k] = 0;
            r.at += length;
            for (k = 0; name[k]; k++) if (name[k] < 32 || name[k] > 126) name[k] = '?';
        }
        else if (kind == 'n') snprintf( name, sizeof(name), "field %llu", (unsigned long long)length );
        else { r.bad = 1; break; }
        for (k = 0; k < sizeof(report_shown) / sizeof(*report_shown); k++)
            if (!strcmp( name, report_shown[k] )) break;
        if (k < sizeof(report_shown) / sizeof(*report_shown))
        {
            fprintf( out, "  %s: ", name );
            report_value( &r, out, 0 );
            fprintf( out, "\n" );
        }
        else
        {
            report_value( &r, NULL, 0 );
            if (used + strlen( name ) + 2 < sizeof(names)) used += sprintf( names + used, " %s", name );
            others++;
        }
        if (!r.bad) read++;
    }
    fprintf( out, "  %u of %llu fields read%s; %u not shown:%.*s\n", read, (unsigned long long)fields,
             r.bad ? ", then the format was not as expected" : "", others, (int)used, names );
    return read;
}
