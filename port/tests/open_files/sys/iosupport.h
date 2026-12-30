#include <stddef.h>
struct _reent { int _errno; void *deviceData; };
struct _reent *__getreent(void);
typedef struct { unsigned int device, refcount; void *fileStruct; } __handle;
typedef struct { size_t structSize; int (*close_r)( struct _reent *, void * ); void *deviceData; } devoptab_t;
extern const devoptab_t *devoptab_list[];
