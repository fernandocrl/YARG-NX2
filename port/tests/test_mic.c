/* src/nx_mic.h with a made-up sound service and Windows side. */
#include <assert.h>
#include <malloc.h>
#include <math.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
typedef uint32_t u32, DWORD, UINT, UINT32, Result; typedef int32_t s32, HRESULT, NTSTATUS, BOOL; typedef uint64_t u64, UINT64, UINT_PTR, stream_handle;
typedef uint8_t BYTE; typedef uint16_t WCHAR, WORD; typedef void *HANDLE; typedef size_t SIZE_T; typedef int64_t REFERENCE_TIME;
typedef union { int64_t QuadPart; } LARGE_INTEGER; typedef struct { u64 x; } Service; typedef int AudioInState, PcmFormat;
typedef struct AudioInBuffer AudioInBuffer; struct AudioInBuffer { AudioInBuffer *next; void *buffer; u64 buffer_size, data_size, data_offset; };
typedef struct { WORD wFormatTag, nChannels; DWORD nSamplesPerSec, nAvgBytesPerSec; WORD nBlockAlign, wBitsPerSample, cbSize; } WAVEFORMATEX;
enum { FALSE, TRUE }; enum { eRender, eCapture }; enum { WAVE_FORMAT_PCM = 1, WAVE_FORMAT_IEEE_FLOAT = 3 };
#define STATUS_SUCCESS 0
#define S_OK 0
#define S_FALSE 1
#define E_NOTIMPL -1
#define E_INVALIDARG -2
#define E_OUTOFMEMORY -3
#define AUDCLNT_E_UNSUPPORTED_FORMAT -4
#define AUDCLNT_E_EXCLUSIVE_MODE_NOT_ALLOWED -5
#define AUDCLNT_E_DEVICE_INVALIDATED -6
#define AUDCLNT_E_NOT_STOPPED -7
#define AUDCLNT_E_EVENTHANDLE_NOT_SET -8
#define AUDCLNT_E_OUT_OF_ORDER -9
#define AUDCLNT_E_INVALID_SIZE -10
#define AUDCLNT_E_BUFFER_OPERATION_PENDING -11
#define AUDCLNT_E_EVENTHANDLE_NOT_EXPECTED -12
#define AUDCLNT_S_BUFFER_EMPTY 0x8890001
#define AUDCLNT_SHAREMODE_SHARED 0
#define AUDCLNT_STREAMFLAGS_EVENTCALLBACK 0x40000
#define AUDCLNT_BUFFERFLAGS_DATA_DISCONTINUITY 1
#define HRESULT_FROM_WIN32(x) (-100 - (x))
#define ERROR_INSUFFICIENT_BUFFER 1
#define ERROR_INVALID_NAME 2
#define MEM_RESERVE 1
#define MEM_COMMIT 2
#define MEM_RELEASE 3
#define PAGE_READWRITE 4
#define NX_RATE 48000
#define R_FAILED(r) ((r) != 0)
#define R_SUCCEEDED(r) ((r) == 0)
#define CUR_THREAD_HANDLE 0
struct endpoint { unsigned name, device; };
struct get_endpoint_ids_params { int flow; struct endpoint *endpoints; unsigned size; HRESULT result; unsigned num, default_idx; };
#define P(n, ...) struct n##_params { stream_handle stream; HRESULT result; __VA_ARGS__ };
P(release_stream,) P(start,) P(stop,) P(reset,) P(is_started,) P(get_buffer_size, UINT32 *frames;) P(get_latency, REFERENCE_TIME *latency;)
P(get_current_padding, UINT32 *padding;) P(get_next_packet_size, UINT32 *frames;) P(get_frequency, UINT64 *freq;) P(set_event_handle, HANDLE event;)
P(get_position, BOOL device; UINT64 *pos, *qpctime;) P(set_volumes,) P(release_capture_buffer, UINT32 done;)
P(get_capture_buffer, BYTE **data; UINT32 *frames; UINT *flags; UINT64 *devpos, *qpcpos;)
struct create_stream_params { int flow, share; DWORD flags; REFERENCE_TIME duration; const WAVEFORMATEX *fmt; HRESULT result; UINT32 *channel_count; stream_handle *stream; };
struct is_format_supported_params { int flow, share; const WAVEFORMATEX *fmt_in; HRESULT result; }; struct get_mix_format_params { int flow; HRESULT result; };
#define OLD(n) static NTSTATUS nx_##n( void *a ) { (void)a; assert( !"the sound driver was called" ); return 0; }
OLD(get_endpoint_ids) OLD(is_format_supported) OLD(create_stream) OLD(release_stream) OLD(start) OLD(stop) OLD(reset) OLD(get_capture_buffer) OLD(release_capture_buffer)
OLD(get_position) OLD(set_volumes) OLD(set_event_handle) OLD(is_started) OLD(get_buffer_size) OLD(get_latency) OLD(get_current_padding) OLD(get_next_packet_size) OLD(get_frequency)
static NTSTATUS nx_get_mix_format( void *a ) { (void)a; return 0; }
static BOOL nx_format( const WAVEFORMATEX *f ) { return f->nChannels > 0; } static unsigned nx_format_tag( const WAVEFORMATEX *f ) { return f->wFormatTag; }
/* the service: a tone of 440 Hz from the second device, zeros from the first */
static AudioInBuffer *queue[8]; static _Atomic unsigned device; static unsigned queued, opened, closed, refuse, events; static u64 sample; static Service in, manager;
static Result audinInitialize(void) { if (refuse) return 0xd401; opened++; device = 0; queued = 0; return 0; } static void audinExit(void) { closed++; }
static u32 audinGetChannelCount(void) { return 0x20000; } static Service *audinGetServiceSession_AudioIn(void) { return &in; } static void serviceClose( Service *s ) { (void)s; queued = 0; }
static Result audinListAudioIns( char *n, s32 c, u32 *o ) { assert( c == 8 ); strcpy( n, "BuiltInHeadset" ); strcpy( n + 256, "Other" ); *o = 2; return 0; }
static Result audinOpenAudioIn( const char *n, char *o, u32 r, u32 c, u32 *ro, u32 *co, PcmFormat *f, AudioInState *s )
{ (void)r; (void)c; device = !strcmp( n, "Other" ); strcpy( o, n ); *ro = 48000; *co = 0x20000; *f = 2; *s = 1; return 0; }
static Result audinStartAudioIn(void) { return 0; } static Result audinStopAudioIn(void) { return 0; }
static Result audinAppendAudioInBuffer( AudioInBuffer *b ) { assert( queued < 8 && b->data_size == 1920 && !((uintptr_t)b->buffer & 4095) ); queue[queued++] = b; return 0; }
static Result audinGetReleasedAudioInBuffer( AudioInBuffer **b, u32 *n )
{
    static int turn; *n = 0; if (!queued || turn++ % 2) return 0;
    *b = queue[0]; memmove( queue, queue + 1, --queued * sizeof(*queue) ); *n = 1;
    for (int i = 0; i < 480; i++, sample++) for (int c = 0; c < 2; c++) ((short *)(*b)->buffer)[i * 2 + c] = device ? 16000 * sin( sample * 2 * M_PI * 440 / 48000 ) : 0;
    return 0;
}
static u64 armGetSystemTick(void) { static _Atomic u64 t; return t += 5000000; } static u64 armTicksToNs( u64 t ) { return t; }
static void armDCacheFlush( void *a, size_t n ) { (void)a; (void)n; } static void svcSetThreadPriority( int h, int p ) { (void)h; (void)p; }
static int GetCurrentProcess(void) { return 0; } static int NtAllocateVirtualMemory( int p, void **a, u64 z, SIZE_T *n, int t, int r ) { (void)p; (void)z; (void)t; (void)r; return !(*a = malloc( *n )); }
static void NtFreeVirtualMemory( int p, void **a, SIZE_T *n, int t ) { (void)p; (void)n; (void)t; free( *a ); }
static void NtQueryPerformanceCounter( LARGE_INTEGER *a, LARGE_INTEGER *f ) { a->QuadPart = 10000000; if (f) f->QuadPart = 10000000; }
static void NtSetEvent( HANDLE h, void *x ) { (void)x; assert( h == (HANDLE)5 ); __atomic_add_fetch( &events, 1, __ATOMIC_RELAXED ); }
static void NtDelayExecution( BOOL a, LARGE_INTEGER *t ) { (void)a; (void)t; usleep( 200 ); }
static void NtWaitForSingleObject( HANDLE h, BOOL a, void *t ) { (void)a; (void)t; pthread_join( (pthread_t)h, NULL ); } static void NtClose( HANDLE h ) { (void)h; }
static void (*thread_main)( void * ); static void *run( void *a ) { thread_main( a ); return NULL; }
static NTSTATUS create_unix_thread( HANDLE *h, const WCHAR *n, void (*f)( void * ), void *a ) { (void)n; thread_main = f; return pthread_create( (pthread_t *)h, NULL, run, a ); }
void wine_nx_runtime_trace( const char *l ) { puts( l ); }
#include "../src/nx_mic.h"
static void record( unsigned rate, unsigned channels, unsigned tag, unsigned bits )
{
    WAVEFORMATEX f = { tag, channels, rate, rate * channels * bits / 8, channels * bits / 8, bits, 0 }; stream_handle s = 0; UINT32 n = 0, count; BYTE *data; UINT flags; UINT64 at, qpc, expect = 0;
    struct create_stream_params c = { eCapture, 0, AUDCLNT_STREAMFLAGS_EVENTCALLBACK, 200000, &f, 0, &n, &s };
    nx2_create_stream( &c ); assert( c.result == S_OK && s && n == channels );
    struct start_params st = { s, 0 }; nx2_start( &st ); assert( st.result == AUDCLNT_E_EVENTHANDLE_NOT_SET );
    struct set_event_handle_params e = { s, 0, (HANDLE)5 }; nx2_set_event_handle( &e ); assert( !e.result ); nx2_start( &st ); assert( !st.result );
    double peak = 0, last = 0; unsigned crossings = 0, got = 0, tries = 0;
    while (got < rate)
    {
        struct get_capture_buffer_params g = { s, 0, &data, &count, &flags, &at, &qpc }; struct release_capture_buffer_params r = { s, 0, 0 };
        nx2_get_capture_buffer( &g ); assert( tries++ < 2000000 ); if (g.result == AUDCLNT_S_BUFFER_EMPTY) { assert( !count ); usleep( 100 ); continue; }
        assert( !g.result && count == rate / 100 && at == expect ); expect += count;
        for (unsigned i = 0; i < count; i++)
        {
            double v; const BYTE *q = data + i * f.nBlockAlign; if (tag == 3) { float x; memcpy( &x, q, 4 ); v = x; } else if (bits == 16) { short x; memcpy( &x, q, 2 ); v = x / 32768.0; } else { int x = 0; memcpy( (char *)&x + 1, q, 3 ); v = x / 2147483648.0; }
            if (channels == 2) assert( !memcmp( q, q + bits / 8, bits / 8 ) );
            if (device && !(flags & 1)) { if (fabs( v ) > peak) peak = fabs( v ); crossings += last < 0 && v >= 0; got++; } last = v;
        }
        r.done = count + 1; nx2_release_capture_buffer( &r ); assert( r.result == AUDCLNT_E_INVALID_SIZE );
        r.done = count; nx2_release_capture_buffer( &r ); assert( !r.result );
    }
    printf( "%u Hz %u channels %u bits: peak %.3f, %u periods in a second\n", rate, channels, bits, peak, crossings );
    assert( peak > 0.45 && peak < 0.5 && abs( (int)crossings - 440 ) < 12 );
    struct stop_params sp = { s, 0 }; nx2_stop( &sp ); assert( !sp.result ); struct release_stream_params rs = { s, 0 }; nx2_release_stream( &rs ); assert( opened == closed && !mic_thread );
}
int main(void)
{
    struct get_endpoint_ids_params ids = { eCapture, NULL, 0, 0, 0, 0 }; nx2_get_endpoint_ids( &ids ); assert( ids.num == 1 && ids.result && ids.size ); ids.endpoints = malloc( ids.size ); nx2_get_endpoint_ids( &ids ); assert( !ids.result ); assert( !opened );
    record( 48000, 2, 3, 32 ); record( 44100, 1, 1, 16 ); record( 16000, 2, 1, 24 );
    refuse = 1; WAVEFORMATEX f = { 3, 2, 48000, 384000, 8, 32, 0 }; stream_handle s; UINT32 n; struct create_stream_params c = { eCapture, 0, 0, 200000, &f, 0, &n, &s }; nx2_create_stream( &c ); assert( c.result == AUDCLNT_E_DEVICE_INVALIDATED );
    for (int hz = 85; hz <= 900; hz += 45)  /* a voice's many tones, some louder than its note, and noise */
    {
        static float voice[MIC_HEARD]; unsigned int alike, got;
        for (int i = 0; i < MIC_HEARD; i++) { double t = 6.28318530718 * hz * i / 48000; voice[i] = .1 * sin( t ) + .15 * sin( 2 * t + 1 ) + .08 * sin( 3 * t + 2 ) + .02 * (rand() / (double)RAND_MAX - .5); }
        got = mic_note( voice, &alike ); assert( fabs( (double)got - hz ) < 2 + hz * .02 && alike > 80 );
        for (int i = 0; i < MIC_HEARD; i++) voice[i] = rand() / (double)RAND_MAX - .5;
        mic_note( voice, &alike ); assert( alike < 40 );
    }
    assert( events ); free( ids.endpoints ); puts( "mic ok" ); return 0;
}
