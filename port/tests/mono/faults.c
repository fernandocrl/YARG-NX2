/* Runs a program under a debugger and lists every CPU fault it handles itself,
 * which the console would not hand back. faults.exe <seconds> <command line...> */
#include <windows.h>
#include <psapi.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static struct { ULONG64 at; DWORD code; DWORD tid; int n; ULONG64 of; double when; ULONG64 st[6]; } seen[512];
static int count;
static struct { ULONG64 base, size; char name[64]; } mod[512];
static int mods;
static void name( ULONG64 a, char *out )
{
    for (int i = 0; i < mods; i++) if (a >= mod[i].base && a < mod[i].base + mod[i].size) { sprintf( out, "%s+0x%llx", mod[i].name, a - mod[i].base ); return; }
    sprintf( out, "jit:0x%llx", a );
}
static void add( HANDLE p, HANDLE f, void *base )
{
    char path[MAX_PATH] = "?"; IMAGE_DOS_HEADER d; IMAGE_NT_HEADERS64 n; SIZE_T r;
    if (mods >= 512) return;
    if (f) GetFinalPathNameByHandleA( f, path, sizeof(path), 0 );
    ReadProcessMemory( p, base, &d, sizeof(d), &r ); ReadProcessMemory( p, (char *)base + d.e_lfanew, &n, sizeof(n), &r );
    mod[mods].base = (ULONG64)base; mod[mods].size = n.OptionalHeader.SizeOfImage;
    char *s = strrchr( path, '\\' ); snprintf( mod[mods++].name, 64, "%s", s ? s + 1 : path );
}
int main( int c, char **v )
{
    char *cmd = GetCommandLineA(), *q; STARTUPINFOA si = { sizeof(si) }; PROCESS_INFORMATION pi; DEBUG_EVENT e;
    ULONGLONG t0 = GetTickCount64(), end = t0 + atoi( v[1] ) * 1000ull; int first = 1, total = 0; HANDLE proc;
    q = strstr( cmd, " -- " ); if (!q) return 2;
    if (!CreateProcessA( NULL, q + 4, NULL, NULL, FALSE, DEBUG_ONLY_THIS_PROCESS | CREATE_NO_WINDOW, NULL, NULL, &si, &pi )) { printf( "start failed %lu\n", GetLastError() ); return 2; }
    proc = pi.hProcess;
    while (GetTickCount64() < end)
    {
        DWORD how = DBG_CONTINUE;
        if (!WaitForDebugEvent( &e, 200 )) continue;
        if (e.dwDebugEventCode == CREATE_PROCESS_DEBUG_EVENT) add( proc, e.u.CreateProcessInfo.hFile, e.u.CreateProcessInfo.lpBaseOfImage );
        else if (e.dwDebugEventCode == LOAD_DLL_DEBUG_EVENT) { add( proc, e.u.LoadDll.hFile, e.u.LoadDll.lpBaseOfDll ); if (e.u.LoadDll.hFile) CloseHandle( e.u.LoadDll.hFile ); }
        else if (e.dwDebugEventCode == EXIT_PROCESS_DEBUG_EVENT) { printf( "ended by itself, code %lx\n", e.u.ExitProcess.dwExitCode ); ContinueDebugEvent( e.dwProcessId, e.dwThreadId, how ); break; }
        else if (e.dwDebugEventCode == EXCEPTION_DEBUG_EVENT)
        {
            EXCEPTION_RECORD *r = &e.u.Exception.ExceptionRecord; DWORD k = r->ExceptionCode;
            if (k == EXCEPTION_BREAKPOINT && first) first = 0;
            else
            {
                how = DBG_EXCEPTION_NOT_HANDLED;
                if (k == EXCEPTION_ACCESS_VIOLATION || k == EXCEPTION_INT_DIVIDE_BY_ZERO || k == EXCEPTION_INT_OVERFLOW || k == EXCEPTION_ILLEGAL_INSTRUCTION || k == EXCEPTION_BREAKPOINT || k == EXCEPTION_SINGLE_STEP || k == EXCEPTION_GUARD_PAGE || k == EXCEPTION_IN_PAGE_ERROR || k == EXCEPTION_STACK_OVERFLOW)
                {
                    int i; total++;
                    for (i = 0; i < count; i++) if (seen[i].at == (ULONG64)r->ExceptionAddress && seen[i].code == k) break;
                    if (i == count && count < 512)
                    {
                        count++; seen[i].at = (ULONG64)r->ExceptionAddress; seen[i].code = k; seen[i].tid = e.dwThreadId; seen[i].when = (GetTickCount64() - t0) / 1000.0;
                        seen[i].of = r->NumberParameters > 1 ? r->ExceptionInformation[1] : 0;
                    }
                    seen[i < 512 ? i : 511].n++;
                }
            }
        }
        ContinueDebugEvent( e.dwProcessId, e.dwThreadId, how );
    }
    TerminateProcess( proc, 0 );
    printf( "%d faults at %d places\n", total, count );
    for (int i = 0; i < count; i++) { char n[128]; name( seen[i].at, n ); printf( "  %.1f s  %08lx  %s  of 0x%llx  x%d  thread %lu%s\n", seen[i].when, seen[i].code, n, seen[i].of, seen[i].n, seen[i].tid, seen[i].tid == pi.dwThreadId ? " (main)" : "" ); }
    return 0;
}
