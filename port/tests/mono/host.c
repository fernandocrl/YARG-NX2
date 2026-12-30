/* Runs T.exe in YARG's own Mono and counts the CPU exceptions it needs. host.exe <mono dll> <Managed> <etc> <T.exe> */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
static volatile LONG av, div0, other;
static LONG CALLBACK seen( EXCEPTION_POINTERS *p )
{
    DWORD c = p->ExceptionRecord->ExceptionCode;
    if (c == EXCEPTION_ACCESS_VIOLATION) { av++; if (getenv("SHOW")) { printf( "    bad read at %p of %llx /* verbose */\n", p->ExceptionRecord->ExceptionAddress, (unsigned long long)p->ExceptionRecord->ExceptionInformation[1] ); fflush( stdout ); } }
    else if (c == EXCEPTION_INT_DIVIDE_BY_ZERO || c == EXCEPTION_INT_OVERFLOW) div0++;
    else if (c >= 0xc0000000u) { other++; printf( "code %lx\n", c ); }
    return EXCEPTION_CONTINUE_SEARCH;
}
int main( int c, char **v )
{
    HMODULE m = LoadLibraryA( v[1] );
    if (!m) { printf( "no mono: %lu\n", GetLastError() ); return 2; }
#define F(r,n,...) r (*n)(__VA_ARGS__) = (void *)GetProcAddress( m, #n )
    F(void, mono_set_dirs, const char *, const char *); F(void, mono_set_assemblies_path, const char *);
    F(void *, mono_jit_init_version, const char *, const char *); F(void *, mono_domain_assembly_open, void *, const char *);
    F(int, mono_jit_exec, void *, void *, int, char **);
    mono_set_assemblies_path( v[2] ); mono_set_dirs( v[2], v[3] );
    void *d = mono_jit_init_version( "t", "v4.0.30319" ); 
    AddVectoredExceptionHandler( 1, seen ); /* after Mono's own, so this one is asked first */
    void *a = mono_domain_assembly_open( d, v[4] );
    if (!a) { puts( "no T.exe" ); return 2; }
    mono_jit_exec( d, a, 1, v + 4 );
    printf( "CPU exceptions needed: %ld bad reads, %ld divisions, %ld others\n", av, div0, other ); fflush( stdout );
    ExitProcess( 0 );
}
