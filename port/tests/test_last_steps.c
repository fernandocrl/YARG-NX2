/* The recorder with a console that is made up: the file it leaves, over its end and round. */
#include <assert.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
typedef uint32_t Handle,Result,u32; typedef uint64_t u64; typedef int64_t s64;
typedef struct{int x;}Thread; typedef struct{FILE*f;}FsFile; typedef struct{int x;}FsFileSystem;
typedef struct{u64 addr,size;u32 perm;}MemoryInfo; typedef struct{struct{u64 x;}cpu_gprs[29];u64 fp,lr,sp;struct{u64 x;}pc;u32 psr;}ThreadContext;
enum{ThreadActivity_Paused,ThreadActivity_Runnable,FsOpenMode_Write,FsWriteOption_None};
#define R_FAILED(r) ((r)!=0)
#define R_SUCCEEDED(r) ((r)==0)
#define FS_MAX_PATH 256
#define NX_PROF_MAX_THREADS 1024
static struct{Handle handle;unsigned tid;char kind;}registry[NX_PROF_MAX_THREADS];
static pthread_mutex_t profile_mutex=PTHREAD_MUTEX_INITIALIZER,registry_mutex=PTHREAD_MUTEX_INITIALIZER; static int paused,closed; static u64 clockt; static s64 most;
unsigned wine_nx_vk_presents, wine_nx_jit_writes=200000; static u64 stack[4096];
static int readable(u64 a,MemoryInfo*i){u64 b=(uintptr_t)stack;if(a<b||a>=b+sizeof stack)return 0;i->addr=b;i->size=sizeof stack;return 1;}
static Handle threadGetCurHandle(void){return 999;} static u64 thread_ticks(Handle h){return h%2?++clockt:7;}
static Result svcSetThreadActivity(Handle h,int a){if(h==5&&a==ThreadActivity_Paused)return 1;paused+=a==ThreadActivity_Paused?1:-1;return 0;}
static Result svcGetThreadContext3(ThreadContext*c,Handle h){assert(paused==1);memset(c,0,sizeof*c);c->pc.x=(uintptr_t)(stack+100)+h;c->sp=(uintptr_t)(stack+4090);c->cpu_gprs[23].x=(uintptr_t)(stack+200);c->fp=(uintptr_t)(stack+300);return h==7;}
static int steps_running,boost;enum{ApmCpuBoostMode_Normal,ApmCpuBoostMode_FastLoad};static Result appletSetCpuBoostMode(int m){boost=m;return 0;} static Result appletCancelCpuBoostMode(void){boost=0;return 0;}
static u64 armGetSystemTick(void){return ++clockt;} static u64 armTicksToNs(u64 t){return t*1000;} static void svcSleepThread(s64 n){static int k;(void)n;assert(boost==(k<10));if(++k==10)wine_nx_vk_presents=60;if(k>12000)steps_running=0;}
static FsFileSystem*fsdevGetDeviceFileSystem(const char*n){static FsFileSystem f;(void)n;return&f;} static Result fsFsDeleteFile(FsFileSystem*f,const char*p){(void)f;return unlink(p);}
static Result fsFsCreateFile(FsFileSystem*f,const char*p,s64 n,u32 o){(void)f;(void)o;FILE*x=fopen(p,"w");int r=ftruncate(fileno(x),n);fclose(x);return r;}
static Result fsFsOpenFile(FsFileSystem*f,const char*p,u32 m,FsFile*o){(void)f;(void)m;o->f=fopen(p,"r+");return!o->f;}
static Result fsFileWrite(FsFile*f,s64 at,const void*d,size_t n,u32 o){(void)o;assert(!paused&&n);assert(at+(s64)n<=32*1024*1024);if(at+(s64)n>most)most=at+n;fseek(f->f,at,0);return fwrite(d,1,n,f->f)!=n;}
static void fsFileClose(FsFile*f){fclose(f->f);closed=1;} static void wine_nx_runtime_trace(const char*t){puts(t);}
static int envIsSyscallHinted(int n){(void)n;return 1;} static Result threadCreate(Thread*t,void(*f)(void*),void*a,void*s,size_t n,int p,int c){(void)t;(void)f;(void)a;(void)s;(void)n;(void)p;(void)c;return 0;}
static Result threadStart(Thread*t){(void)t;return 0;} static void threadClose(Thread*t){(void)t;} static int waiterForThread(Thread*t){(void)t;return 0;} static Result waitSingle(int w,u64 n){(void)w;(void)n;return 0;}
#define access(p,m) (assert(strstr(p,"yarg-profile")),0)
#include "../src/last_steps.h"
int main(int c,char**v){assert(c==2);assert(sizeof(struct step)==2032);
  for(int i=0;i<9;i++){registry[i].handle=i+1;registry[i].tid=i%2?100+i:4;registry[i].kind=i==8?'s':'w';}
  stack[300]=(uintptr_t)(stack+310);stack[301]=0x1111;stack[310]=(uintptr_t)(stack+305);stack[311]=0x2222;
  yarg_nx2_hold_threads(1,2,3,4);assert(paused==8&&pthread_mutex_trylock(&profile_mutex));yarg_nx2_release_threads();assert(!paused);yarg_nx2_report_hold();yarg_nx2_report_hold();
  yarg_nx2_steps_start(v[1]);steps_main(v[1]);yarg_nx2_steps_stop();assert(closed&&!paused&&!boost&&most==32*1024*1024-32*1024*1024%2032);{FILE*f=fopen(v[1],"rb");struct step one;for(int i=0;i<16000;i++){assert(fread(&one,sizeof one,1,f)==1);assert(one.mark==STEP_MARK&&one.tid==4);}fclose(f);}puts("recorder ok");return 0;}
