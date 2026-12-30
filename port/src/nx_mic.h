/* The console's microphone as a Windows recording device. Part of audio_unix.c.
 * The sound service is asked only once a program starts to record, so that a console that
 * refuses it changes nothing else. */
#include <math.h>
#define MIC_FRAMES   480   /* 10 ms at 48 kHz */
#define MIC_BUFFERS  4
#define MIC_NAMES    8
#define MIC_NAME     0x100
#define MIC_STREAMS  4
#define MIC_WAIT_NS  3000000000ull  /* YARG is not ready for sound until its own start is through,
                                     * and then records no more: a real sound card is slower */

struct nx_mic
{
    int used;
    BOOL running;
    HANDLE event;
    DWORD flags;
    unsigned int rate, channels, bits, tag, frame, packet;  /* packet: frames in 10 ms */
    float *ring;             /* one channel */
    unsigned int capacity, read, held, locked;
    UINT64 taken;            /* frames handed out */
    BOOL lost;
    UINT64 from;             /* when the first sound may arrive */
    double at;               /* place of the next frame between the last sample and the new ones */
    float last;
    BYTE *data;
};

extern void wine_nx_runtime_trace( const char *line );

static pthread_mutex_t mic_lock = PTHREAD_MUTEX_INITIALIZER;
static struct nx_mic mics[MIC_STREAMS];
static AudioInBuffer mic_buffers[MIC_BUFFERS];
static HANDLE mic_thread;
static BOOL mic_ready, mic_quit;
static unsigned int mic_channels, mic_names, mic_tried, mic_quiet, mic_told, mic_count;
static int mic_peak;
static char mic_name[MIC_NAMES][MIC_NAME] __attribute__((aligned(4096)));

static void mic_say( const char *what, unsigned int value, const char *more )
{
    char line[200];

    snprintf( line, sizeof(line), "[MIC] %s: %#x %.120s", what, value, more );
    wine_nx_runtime_trace( line );
}

static struct nx_mic *nx_mic_of( stream_handle handle )
{
    struct nx_mic *mic = (struct nx_mic *)(UINT_PTR)handle;
    return mic >= mics && mic < mics + MIC_STREAMS ? mic : NULL;
}

static BOOL mic_give_buffers( void )
{
    unsigned int i;
    Result rc = 0;

    for (i = 0; i < MIC_BUFFERS && R_SUCCEEDED( rc ); i++)
    {
        mic_buffers[i].next = NULL;
        mic_buffers[i].buffer_size = 0x1000;
        mic_buffers[i].data_size = MIC_FRAMES * 2 * mic_channels;
        mic_buffers[i].data_offset = 0;
        memset( mic_buffers[i].buffer, 0, 0x1000 );
        armDCacheFlush( mic_buffers[i].buffer, 0x1000 );
        rc = audinAppendAudioInBuffer( &mic_buffers[i] );
    }
    if (R_SUCCEEDED( rc )) rc = audinStartAudioIn();
    if (R_FAILED( rc )) mic_say( "cannot start", rc, "" );
    return R_SUCCEEDED( rc );
}

/* The service gives the count in the upper or the lower half. */
static unsigned int mic_channel_count( u32 value )
{
    if (value >> 16) value >>= 16;
    return value >= 1 && value <= 6 ? value : 2;
}

static BOOL mic_open( void )
{
    unsigned int i;
    Result rc;

    if (mic_ready) return TRUE;
    for (i = 0; i < MIC_BUFFERS; i++)
        if (!mic_buffers[i].buffer && !(mic_buffers[i].buffer = memalign( 0x1000, 0x1000 ))) return FALSE;
    if (R_FAILED( rc = audinInitialize() )) { mic_say( "the console refused", rc, "" ); return FALSE; }
    mic_channels = mic_channel_count( audinGetChannelCount() );
    mic_say( "opened, channels", audinGetChannelCount(), "" );
    mic_names = 0;
    if (R_FAILED( rc = audinListAudioIns( mic_name[0], MIC_NAMES, &mic_names ) )) { mic_say( "no list", rc, "" ); mic_names = 0; }
    if (mic_names > MIC_NAMES) mic_names = MIC_NAMES;
    for (i = 0; i < mic_names; i++) { mic_name[i][MIC_NAME - 1] = 0; mic_say( "device", i, mic_name[i] ); }
    mic_tried = mic_quiet = mic_count = mic_told = 0;
    mic_peak = 0;
    if (!mic_give_buffers()) { audinExit(); return FALSE; }
    return mic_ready = TRUE;
}

/* Not one sample but zero for some seconds: not a microphone in use. Tries the others once. */
static void mic_try_next( void )
{
    char name[MIC_NAME] = "", opened[MIC_NAME] = "";
    u32 rate = 0, channels = 0;
    AudioInState state;
    PcmFormat format;
    Result rc;

    mic_quiet = 0;
    if (mic_tried > mic_names || mic_names < 2) return;
    if (mic_tried < mic_names) memcpy( name, mic_name[mic_tried], sizeof(name) );  /* last: the console's own choice */
    mic_tried++;
    audinStopAudioIn();
    serviceClose( audinGetServiceSession_AudioIn() );
    rc = audinOpenAudioIn( name, opened, NX_RATE, 0x20000, &rate, &channels, &format, &state );
    mic_say( "silent, so trying another", rc, opened );
    if (R_FAILED( rc )) return;
    mic_channels = mic_channel_count( channels );
    mic_give_buffers();
}

static void mic_feed( struct nx_mic *mic, const float *in, unsigned int count )
{
    const double step = (double)NX_RATE / mic->rate;

    /* in[-1] is mic->last */
    for (; mic->at < count; mic->at += step)
    {
        const unsigned int i = (unsigned int)mic->at;
        const float from = i ? in[i - 1] : mic->last, part = (float)(mic->at - i);

        if (mic->held == mic->capacity)
        {
            if (mic->locked) { mic->lost = TRUE; continue; }  /* the program has the oldest in hand */
            mic->read = (mic->read + 1) % mic->capacity;
            mic->held--;
            mic->lost = TRUE;
        }
        mic->ring[(mic->read + mic->held++) % mic->capacity] = from + (in[i] - from) * part;
    }
    mic->at -= count;
    mic->last = in[count - 1];
}

/* The note of a loud moment, for the log: whether what arrives is good enough to tell one.
 * The lag at which the sound is most like itself, 80 to 1000 Hz. */
#define MIC_HEARD 1680
static float mic_heard[MIC_HEARD];
static unsigned int mic_heard_count;

static unsigned int mic_note( const float *in, unsigned int *alike )
{
    const unsigned int most = NX_RATE / 80, least = NX_RATE / 1000, length = MIC_HEARD - most;
    float best = 0, all[NX_RATE / 80 + 1];
    unsigned int lag, i;

    for (lag = least; lag <= most; lag++)
    {
        float both = 0, first = 1e-9f, second = 1e-9f;

        for (i = 0; i < length; i += 2) { both += in[i] * in[i + lag]; first += in[i] * in[i]; second += in[i + lag] * in[i + lag]; }
        all[lag] = both / sqrtf( first * second );
        if (all[lag] > best) best = all[lag];
    }
    *alike = (unsigned int)(best * 100);
    /* The first top that is about as high: the others are whole multiples of it. */
    for (lag = least + 1; lag < most; lag++)
        if (all[lag] > best * 0.93f && all[lag] >= all[lag - 1] && all[lag] >= all[lag + 1]) return NX_RATE / lag;
    return 0;
}

static void mic_hear( const float *in, unsigned int count, int loud )
{
    unsigned int i;

    if (mic_heard_count == MIC_HEARD || (!mic_heard_count && !loud)) return;
    for (i = 0; i < count && mic_heard_count < MIC_HEARD; i++) mic_heard[mic_heard_count++] = in[i];
}

static void mic_pump( void )
{
    float mono[0x1000 / sizeof(short)];
    const UINT64 now = armTicksToNs( armGetSystemTick() );
    unsigned int i, c, turns;

    for (turns = 0; turns < MIC_BUFFERS * 2; turns++)
    {
        AudioInBuffer *done = NULL;
        unsigned int frames;
        const short *in;
        u32 count = 0;

        if (R_FAILED( audinGetReleasedAudioInBuffer( &done, &count ) ) || !count || !done) return;
        if (done < mic_buffers || done >= mic_buffers + MIC_BUFFERS) return;
        armDCacheFlush( done->buffer, 0x1000 );
        in = done->buffer;
        frames = done->data_size / (2 * mic_channels);
        if (frames > 0x1000 / (2 * mic_channels)) frames = 0x1000 / (2 * mic_channels);
        for (i = 0; i < frames; i++)
        {
            int sum = 0;

            for (c = 0; c < mic_channels; c++)
            {
                const int value = in[i * mic_channels + c];

                sum += value;
                if (abs( value ) > mic_peak) mic_peak = abs( value );
            }
            mono[i] = sum / (32768.0f * mic_channels);
        }
        for (i = c = 0; i < frames; i++) if (fabsf( mono[i] ) > 0.03f) c = 1;
        mic_hear( mono, frames, c );
        for (i = 0; frames && i < MIC_STREAMS; i++) if (mics[i].running && now >= mics[i].from) mic_feed( &mics[i], mono, frames );
        done->data_size = MIC_FRAMES * 2 * mic_channels;
        audinAppendAudioInBuffer( done );
        mic_count++;
        if (!(mic_count % 500) && mic_told < 150)
        {
            char note[60] = "";

            if (mic_heard_count == MIC_HEARD)
            {
                unsigned int alike, hertz = mic_note( mic_heard, &alike );
                snprintf( note, sizeof(note), "a note of %u Hz, %u%% sure", hertz, alike );
            }
            mic_heard_count = 0;
            mic_told++;
            mic_say( "loudest sample in 5 s", mic_peak, note );
        }
        if (!(mic_count % 300) && !mic_peak) mic_quiet = 1;
        if (!(mic_count % 500)) mic_peak = 0;
    }
}

static void mic_main( void *args )
{
    LARGE_INTEGER delay;
    unsigned int i;

    (void)args;
    svcSetThreadPriority( CUR_THREAD_HANDLE, 0x38 );
    delay.QuadPart = -50000;
    for (;;)
    {
        pthread_mutex_lock( &mic_lock );
        if (mic_quit) { pthread_mutex_unlock( &mic_lock ); break; }
        mic_pump();
        if (mic_quiet) mic_try_next();
        for (i = 0; i < MIC_STREAMS; i++)
            if (mics[i].running && mics[i].event && mics[i].held >= mics[i].packet) NtSetEvent( mics[i].event, NULL );
        pthread_mutex_unlock( &mic_lock );
        NtDelayExecution( FALSE, &delay );
    }
}

static NTSTATUS mic_endpoint( struct get_endpoint_ids_params *p )
{
    static const WCHAR name[] = {'M','i','c','r','o','p','h','o','n','e',0};
    static const char device[] = "audin";
    const unsigned int size = sizeof(struct endpoint) + sizeof(name) + sizeof(device);

    p->num = 1;
    p->default_idx = 0;
    p->result = S_OK;
    if (p->size < size) p->result = HRESULT_FROM_WIN32( ERROR_INSUFFICIENT_BUFFER );
    else
    {
        p->endpoints[0].name = sizeof(struct endpoint);
        p->endpoints[0].device = sizeof(struct endpoint) + sizeof(name);
        memcpy( (BYTE *)p->endpoints + p->endpoints[0].name, name, sizeof(name) );
        memcpy( (BYTE *)p->endpoints + p->endpoints[0].device, device, sizeof(device) );
    }
    p->size = size;
    return STATUS_SUCCESS;
}

static void mic_free( struct nx_mic *mic )
{
    SIZE_T size = 0;

    if (mic->data) NtFreeVirtualMemory( GetCurrentProcess(), (void **)&mic->data, &size, MEM_RELEASE );
    free( mic->ring );
    memset( mic, 0, sizeof(*mic) );
}

static NTSTATUS mic_create( struct create_stream_params *p )
{
    struct nx_mic *mic = NULL;
    unsigned int i;
    SIZE_T bytes;

    p->result = AUDCLNT_E_UNSUPPORTED_FORMAT;
    if (!nx_format( p->fmt ) || p->fmt->nSamplesPerSec < 8000 || p->fmt->nSamplesPerSec > 192000) return STATUS_SUCCESS;
    p->result = AUDCLNT_E_EXCLUSIVE_MODE_NOT_ALLOWED;
    if (p->share != AUDCLNT_SHAREMODE_SHARED) return STATUS_SUCCESS;
    p->result = E_INVALIDARG;
    if (p->duration < 0 || p->duration > 20000000) return STATUS_SUCCESS;
    p->result = AUDCLNT_E_DEVICE_INVALIDATED;
    pthread_mutex_lock( &mic_lock );
    for (i = 0; i < MIC_STREAMS && !mic; i++) if (!mics[i].used) mic = &mics[i];
    if (!mic || !mic_open()) goto done;
    p->result = E_OUTOFMEMORY;
    mic->rate = p->fmt->nSamplesPerSec;
    mic->channels = p->fmt->nChannels;
    mic->bits = p->fmt->wBitsPerSample;
    mic->tag = nx_format_tag( p->fmt );
    mic->frame = p->fmt->nBlockAlign;
    mic->packet = mic->rate / 100;
    mic->capacity = (UINT64)p->duration * mic->rate / 10000000;
    if (mic->capacity < mic->packet * 8) mic->capacity = mic->packet * 8;
    mic->flags = p->flags;
    bytes = mic->packet * mic->frame;
    if (!(mic->ring = calloc( mic->capacity, sizeof(float) )) ||
        NtAllocateVirtualMemory( GetCurrentProcess(), (void **)&mic->data, 0, &bytes, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE ))
    {
        mic->data = NULL;
        mic_free( mic );
        goto done;
    }
    mic->used = 1;
    *p->stream = (UINT_PTR)mic;
    *p->channel_count = mic->channels;
    p->result = S_OK;
done:
    pthread_mutex_unlock( &mic_lock );
    mic_say( "a program records", p->result, "" );
    return STATUS_SUCCESS;
}

static NTSTATUS mic_release( struct nx_mic *mic, struct release_stream_params *p )
{
    static pthread_mutex_t closing = PTHREAD_MUTEX_INITIALIZER;
    HANDLE thread = NULL;
    unsigned int i, left = 0;

    pthread_mutex_lock( &closing );
    pthread_mutex_lock( &mic_lock );
    mic_free( mic );
    for (i = 0; i < MIC_STREAMS; i++) left += mics[i].used;
    if (!left && (thread = mic_thread)) mic_quit = TRUE;
    pthread_mutex_unlock( &mic_lock );
    if (thread) { NtWaitForSingleObject( thread, FALSE, NULL ); NtClose( thread ); }
    pthread_mutex_lock( &mic_lock );
    if (thread) { mic_thread = NULL; mic_quit = FALSE; }
    for (i = left = 0; i < MIC_STREAMS; i++) left += mics[i].used;
    if (!left && mic_ready) { audinStopAudioIn(); audinExit(); mic_ready = FALSE; }
    pthread_mutex_unlock( &mic_lock );
    pthread_mutex_unlock( &closing );
    p->result = S_OK;
    return STATUS_SUCCESS;
}

static NTSTATUS mic_start( struct nx_mic *mic, struct start_params *p )
{
    static const WCHAR name[] = {'a','u','d','i','n',0};

    pthread_mutex_lock( &mic_lock );
    if (mic->running) p->result = AUDCLNT_E_NOT_STOPPED;
    else if ((mic->flags & AUDCLNT_STREAMFLAGS_EVENTCALLBACK) && !mic->event) p->result = AUDCLNT_E_EVENTHANDLE_NOT_SET;
    else if (!mic_ready || mic_quit || (!mic_thread && create_unix_thread( &mic_thread, name, mic_main, NULL )))
        p->result = AUDCLNT_E_DEVICE_INVALIDATED;
    else { mic->from = armTicksToNs( armGetSystemTick() ) + MIC_WAIT_NS; mic->running = TRUE; p->result = S_OK; }
    pthread_mutex_unlock( &mic_lock );
    return STATUS_SUCCESS;
}

static void mic_write( const struct nx_mic *mic, BYTE *to, float value )
{
    unsigned int c;

    if (value > 1.0f) value = 1.0f;
    if (value < -1.0f) value = -1.0f;
    for (c = 0; c < mic->channels; c++, to += mic->bits / 8)
    {
        if (mic->tag == WAVE_FORMAT_IEEE_FLOAT) memcpy( to, &value, 4 );
        else if (mic->bits == 8) *to = (BYTE)(int)(128 + value * 127);
        else
        {
            const int whole = (int)(value * 2147483392.0);  /* its upper bytes, whatever the size */
            memcpy( to, (const BYTE *)&whole + 4 - mic->bits / 8, mic->bits / 8 );
        }
    }
}

static NTSTATUS mic_get( struct nx_mic *mic, struct get_capture_buffer_params *p )
{
    LARGE_INTEGER now;
    unsigned int i;

    pthread_mutex_lock( &mic_lock );
    *p->frames = 0;
    if (mic->locked) p->result = AUDCLNT_E_OUT_OF_ORDER;
    else if (mic->held < mic->packet) p->result = AUDCLNT_S_BUFFER_EMPTY;
    else
    {
        for (i = 0; i < mic->packet; i++) mic_write( mic, mic->data + i * mic->frame, mic->ring[(mic->read + i) % mic->capacity] );
        *p->data = mic->data;
        *p->frames = mic->locked = mic->packet;
        *p->flags = mic->lost ? AUDCLNT_BUFFERFLAGS_DATA_DISCONTINUITY : 0;
        mic->lost = FALSE;
        if (p->devpos) *p->devpos = mic->taken;
        if (p->qpcpos)
        {
            LARGE_INTEGER frequency;
            NtQueryPerformanceCounter( &now, &frequency );
            *p->qpcpos = (UINT64)(now.QuadPart * (10000000.0 / frequency.QuadPart)) - (UINT64)mic->held * 10000000 / mic->rate;
        }
        p->result = S_OK;
    }
    pthread_mutex_unlock( &mic_lock );
    return STATUS_SUCCESS;
}

static NTSTATUS mic_done( struct nx_mic *mic, struct release_capture_buffer_params *p )
{
    pthread_mutex_lock( &mic_lock );
    p->result = S_OK;
    if (!p->done) mic->locked = 0;
    else if (!mic->locked) p->result = AUDCLNT_E_OUT_OF_ORDER;
    else if (p->done != mic->locked) p->result = AUDCLNT_E_INVALID_SIZE;
    else
    {
        mic->read = (mic->read + p->done) % mic->capacity;
        mic->held -= p->done;
        mic->taken += p->done;
        mic->locked = 0;
    }
    pthread_mutex_unlock( &mic_lock );
    return STATUS_SUCCESS;
}

/* The driver's entry points: recording streams go to the functions above. */
static NTSTATUS nx2_get_endpoint_ids( void *args )
{
    struct get_endpoint_ids_params *p = args;
    return p->flow == eCapture ? mic_endpoint( p ) : nx_get_endpoint_ids( args );
}
static NTSTATUS nx2_is_format_supported( void *args )
{
    struct is_format_supported_params *p = args;
    if (p->flow != eCapture) return nx_is_format_supported( args );
    p->result = p->share != AUDCLNT_SHAREMODE_SHARED ? AUDCLNT_E_EXCLUSIVE_MODE_NOT_ALLOWED :
                nx_format( p->fmt_in ) ? S_OK : AUDCLNT_E_UNSUPPORTED_FORMAT;
    return STATUS_SUCCESS;
}
static NTSTATUS nx2_get_mix_format( void *args )
{
    struct get_mix_format_params *p = args;
    nx_get_mix_format( args );
    if (p->flow == eCapture) p->result = S_OK;  /* the same: 48 kHz, two channels */
    return STATUS_SUCCESS;
}
static NTSTATUS nx2_create_stream( void *args )
{
    struct create_stream_params *p = args;
    return p->flow == eCapture ? mic_create( p ) : nx_create_stream( args );
}
#define MIC_ENTRY( name, params, call ) \
static NTSTATUS nx2_##name( void *args ) \
{ \
    struct params *p = args; \
    struct nx_mic *mic = nx_mic_of( p->stream ); \
    return mic ? call( mic, p ) : nx_##name( args ); \
}
#define MIC_QUERY( name, member, value ) \
static NTSTATUS mic_##name( struct nx_mic *mic, struct name##_params *p ) \
{ \
    pthread_mutex_lock( &mic_lock ); \
    *p->member = (value); \
    p->result = S_OK; \
    pthread_mutex_unlock( &mic_lock ); \
    return STATUS_SUCCESS; \
} \
MIC_ENTRY( name, name##_params, mic_##name )

static NTSTATUS mic_stop( struct nx_mic *mic, struct stop_params *p )
{
    pthread_mutex_lock( &mic_lock );
    p->result = mic->running ? S_OK : S_FALSE;
    mic->running = FALSE;
    pthread_mutex_unlock( &mic_lock );
    return STATUS_SUCCESS;
}
static NTSTATUS mic_reset( struct nx_mic *mic, struct reset_params *p )
{
    pthread_mutex_lock( &mic_lock );
    if (mic->running) p->result = AUDCLNT_E_NOT_STOPPED;
    else if (mic->locked) p->result = AUDCLNT_E_BUFFER_OPERATION_PENDING;
    else { mic->read = mic->held = 0; mic->taken = 0; p->result = S_OK; }
    pthread_mutex_unlock( &mic_lock );
    return STATUS_SUCCESS;
}
static NTSTATUS mic_event( struct nx_mic *mic, struct set_event_handle_params *p )
{
    pthread_mutex_lock( &mic_lock );
    if (!(mic->flags & AUDCLNT_STREAMFLAGS_EVENTCALLBACK)) p->result = AUDCLNT_E_EVENTHANDLE_NOT_EXPECTED;
    else if (mic->event) p->result = HRESULT_FROM_WIN32( ERROR_INVALID_NAME );
    else { mic->event = p->event; p->result = S_OK; }
    pthread_mutex_unlock( &mic_lock );
    return STATUS_SUCCESS;
}
static NTSTATUS mic_started( struct nx_mic *mic, struct is_started_params *p )
{
    p->result = mic->running ? S_OK : S_FALSE;
    return STATUS_SUCCESS;
}
static NTSTATUS mic_volumes( struct nx_mic *mic, struct set_volumes_params *p )
{ (void)mic; (void)p; return STATUS_SUCCESS; }
static NTSTATUS mic_position( struct nx_mic *mic, struct get_position_params *p )
{
    LARGE_INTEGER now;

    if (p->device) { p->result = E_NOTIMPL; return STATUS_SUCCESS; }
    pthread_mutex_lock( &mic_lock );
    *p->pos = mic->taken + mic->held;
    pthread_mutex_unlock( &mic_lock );
    NtQueryPerformanceCounter( &now, NULL );
    if (p->qpctime) *p->qpctime = now.QuadPart;
    p->result = S_OK;
    return STATUS_SUCCESS;
}

MIC_ENTRY( release_stream, release_stream_params, mic_release )
MIC_ENTRY( start, start_params, mic_start )
MIC_ENTRY( stop, stop_params, mic_stop )
MIC_ENTRY( reset, reset_params, mic_reset )
MIC_ENTRY( get_capture_buffer, get_capture_buffer_params, mic_get )
MIC_ENTRY( release_capture_buffer, release_capture_buffer_params, mic_done )
MIC_ENTRY( get_position, get_position_params, mic_position )
MIC_ENTRY( set_volumes, set_volumes_params, mic_volumes )
MIC_ENTRY( set_event_handle, set_event_handle_params, mic_event )
MIC_ENTRY( is_started, is_started_params, mic_started )
MIC_QUERY( get_buffer_size, frames, mic->capacity )
MIC_QUERY( get_latency, latency, 200000 )
MIC_QUERY( get_current_padding, padding, mic->held )
MIC_QUERY( get_next_packet_size, frames, mic->held >= mic->packet ? mic->packet : 0 )
MIC_QUERY( get_frequency, freq, mic->rate )
