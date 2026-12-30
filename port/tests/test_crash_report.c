#include <assert.h>
#include <stdlib.h>
#include "../crash-reader/report.h"
static uint8_t d[4096]; static size_t n;
static void b(unsigned v){d[n++]=v;} static void s(const char*t){size_t l=strlen(t);if(l<32)b(0xa0|l);else{b(0xd9);b(l);}memcpy(d+n,t,l);n+=l;}
static void u64(uint64_t v){b(0xcf);for(int i=56;i>=0;i-=8)b(v>>i);}
int main(void)
{
    char *text; size_t size; FILE *f=open_memstream(&text,&size); int i;
    b(0xde);b(0);b(7);
    s("ProgramId");s("0100ABCDEF000000"); s("SerialNumber");s("SECRET-SERIAL");
    s("GeneralRegisterAarch64");b(0xdc);b(0);b(33);for(i=0;i<33;i++)u64(0x7ff0000000ull+i);
    s("AbortFlag");b(0xc3); s("Blob");b(0xc5);b(0);b(3);b(1);b(2);b(3); s("AbortType");b(0xce);b(0);b(0);b(1);b(1);
    s("OccurrenceTimestamp");b(0xd3);for(i=0;i<8;i++)b(i);
    assert(report_write(d,n,f)==7); fclose(f);
    assert(strstr(text,"ProgramId: 0100ABCDEF000000")&&strstr(text,"0x7ff0000020\n")&&strstr(text,"AbortType: 0x101"));
    assert(strstr(text,"2 not shown: SerialNumber Blob")&&!strstr(text,"SECRET"));
    free(text); f=fopen("/dev/null","w");
    for(size_t k=0;k<=n;k++){uint8_t*c=malloc(k?k:1);memcpy(c,d,k);report_write(c,k,f);free(c);}
    srand(1);for(i=0;i<300000;i++){size_t k=1+rand()%n;uint8_t*c=malloc(k);memcpy(c,d,k);for(int j=rand()%6;j--;)c[rand()%k]=rand();report_write(c,k,f);free(c);}
    puts("crash report: fields right, private ones not shown, 300000 damaged ones read safely");
}
