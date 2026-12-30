/* The table of open files, in place of libsysbase's handle_manager.c, which
 * has 1,024 places. Each Windows thread holds several for its pipes, so a
 * program with over a hundred threads leaves none for its files. Everything
 * the original object defines is here, so the linker does not take it too.
 * The lowest free place is handed out, as there. */
#include <errno.h>
#include <reent.h>
#include <stdlib.h>
#include <unistd.h>
#include <sys/iosupport.h>
#include <sys/lock.h>

#define PLACES 8192

static __handle std_handles[3] = { { 0, 1, NULL }, { 1, 1, NULL }, { 2, 1, NULL } };
static __handle *places[PLACES] = { &std_handles[0], &std_handles[1], &std_handles[2] };
static int lowest = 3;  /* no place below it is free */
static int in_use = 3, most;
static _LOCK_T lock;

static int is_std( const __handle *handle )
{
    return handle == &std_handles[0] || handle == &std_handles[1] || handle == &std_handles[2];
}

/* These three with the lock held. */
static int find_place(void)
{
    while (lowest < PLACES && places[lowest]) lowest++;
    return lowest < PLACES ? lowest : -1;
}

static void put( int fd, __handle *handle )
{
    places[fd] = handle;
    if (++in_use > most) most = in_use;
}

static void clear( int fd )
{
    if (places[fd]) in_use--;
    places[fd] = NULL;
    if (fd < lowest) lowest = fd;
}

void wine_nx_open_files( int *now, int *highest )
{
    __libc_lock_acquire( &lock );
    *now = in_use;
    *highest = most;
    __libc_lock_release( &lock );
}

void __release_handle( int fd )
{
    if ((unsigned int)fd >= PLACES) return;
    __libc_lock_acquire( &lock );
    if (places[fd] && !is_std( places[fd] )) free( places[fd] );
    clear( fd );
    __libc_lock_release( &lock );
}

int __alloc_handle( int device )
{
    __handle *handle;
    int fd, error = 0;

    __libc_lock_acquire( &lock );
    if ((fd = find_place()) == -1) error = ENFILE;
    else if (!(handle = malloc( sizeof(*handle) + devoptab_list[device]->structSize )))
    {
        fd = -1;
        error = ENOMEM;
    }
    else
    {
        handle->device = device;
        handle->refcount = 1;
        handle->fileStruct = handle + 1;
        put( fd, handle );
    }
    __libc_lock_release( &lock );
    if (error) errno = error;
    return fd;
}

__handle *__get_handle( int fd )
{
    __handle *handle;

    if ((unsigned int)fd >= PLACES) return NULL;
    __libc_lock_acquire( &lock );
    handle = places[fd];
    __libc_lock_release( &lock );
    return handle;
}

int dup( int oldfd )
{
    __handle *handle;
    int fd = -1, error = 0;

    if ((unsigned int)oldfd >= PLACES)
    {
        errno = EBADF;
        return -1;
    }
    __libc_lock_acquire( &lock );
    if (!(handle = places[oldfd])) error = EBADF;
    else if ((fd = find_place()) == -1) error = EMFILE;  /* the original sets no error here */
    else
    {
        handle->refcount++;
        put( fd, handle );
    }
    __libc_lock_release( &lock );
    if (error) errno = error;
    return fd;
}

/* Closes what the handle has open once nothing refers to it. */
static int finish( struct _reent *r, __handle *handle )
{
    const devoptab_t *dev = devoptab_list[handle->device];
    int ret = 0;

    if (dev->close_r)
    {
        r->deviceData = dev->deviceData;
        ret = dev->close_r( r, handle->fileStruct );
    }
    if (!is_std( handle )) free( handle );
    return ret;
}

int dup2( int oldfd, int newfd )
{
    __handle *handle, *old;
    int last;

    if ((unsigned int)oldfd >= PLACES || (unsigned int)newfd >= PLACES)
    {
        errno = EBADF;
        return -1;
    }
    if (oldfd == newfd) return newfd;
    __libc_lock_acquire( &lock );
    if (!(handle = places[oldfd]))
    {
        __libc_lock_release( &lock );
        errno = EBADF;
        return -1;
    }
    old = places[newfd];
    handle->refcount++;
    if (old) places[newfd] = handle;
    else put( newfd, handle );
    last = old && !--old->refcount;
    __libc_lock_release( &lock );
    if (last) finish( __getreent(), old );
    return newfd;
}

int _close_r( struct _reent *r, int fd )
{
    __handle *handle = NULL;
    int last = 0;

    if ((unsigned int)fd < PLACES)
    {
        __libc_lock_acquire( &lock );
        if ((handle = places[fd]))
        {
            last = !--handle->refcount;
            clear( fd );
        }
        __libc_lock_release( &lock );
    }
    if (!handle)
    {
        r->_errno = EBADF;
        return -1;
    }
    return last ? finish( r, handle ) : 0;
}
