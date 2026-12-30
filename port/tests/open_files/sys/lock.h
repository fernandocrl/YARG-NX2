#include <pthread.h>
#define _LOCK_T pthread_mutex_t
#define __libc_lock_acquire pthread_mutex_lock
#define __libc_lock_release pthread_mutex_unlock
