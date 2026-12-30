#define CODE_MAP_TEST
#include "../src/code_map.c"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
static int stop; static unsigned long got, bytes;
static void parse(const unsigned char*p,unsigned n){while(n){struct record r;assert(n>=sizeof r);memcpy(&r,p,sizeof r);p+=sizeof r;n-=sizeof r;
  assert(r.host_size==512&&n>=r.saved);if(r.rip>>32)assert(!r.saved);else for(int i=0;i<r.saved;i++)assert(p[i]==(unsigned char)(r.rip+i));p+=r.saved;n-=r.saved;got++;bytes+=r.saved;}}
static void*reader(void*a){unsigned n;(void)a;while(!__atomic_load_n(&stop,__ATOMIC_ACQUIRE)){const void*p=take(&n);parse(p,n);}return 0;}
static void*writer(void*a){unsigned char*b=malloc(1024);unsigned char*g=a;for(int i=0;i<40000;i++){uint32_t o=400;struct tail t={512,i&1?0x7ff800000000ull+i:(uintptr_t)g+i%3000,1+i%600,0,0};
  memcpy(b,&o,4);memcpy(b+o,&t,sizeof t);yarg_nx2_note_code(b,b,300,1024);}free(b);return 0;}
int main(void){pthread_t w[4],r;unsigned n;unsigned char*g=mmap((void*)0x40000000,8192,3,MAP_PRIVATE|MAP_ANONYMOUS|MAP_FIXED_NOREPLACE,-1,0);assert(g==(void*)0x40000000);
  for(int i=0;i<8192;i++)g[i]=(unsigned char)((uintptr_t)g+i);
  running=1;pthread_create(&r,0,reader,0);for(int i=0;i<4;i++)pthread_create(w+i,0,writer,g);for(int i=0;i<4;i++)pthread_join(w[i],0);
  __atomic_store_n(&stop,1,__ATOMIC_RELEASE);pthread_join(r,0);const void*p=take(&n);parse(p,n);
  assert(got+yarg_nx2_code_map_lost==160000);
  unsigned char*x=malloc(64);for(int i=0;i<200000;i++){for(int j=0;j<64;j++)x[j]=rand();if(i&1)*(uint32_t*)x=16+rand()%48;yarg_nx2_note_code(x,x,64,64);take(&n);}free(x);
  printf("code map: %lu pieces, %lu bytes of code right, %u had no room\n",got,bytes,yarg_nx2_code_map_lost);}
