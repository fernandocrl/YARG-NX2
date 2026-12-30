/*
 * Code-memory mappings through kaiHEN's RO service, for Switch 2.
 *
 * SPDX-License-Identifier: LGPL-2.1-or-later
 *
 * On Switch 1 Wine's memory is made of svcMapProcessCodeMemory aliases, whose
 * permissions svcSetProcessMemoryPermission changes. A Switch 2 game process
 * is granted neither. kaiHEN's RO makes such mappings for it (MapJitImage) but
 *
 *  - RO unmaps only a whole mapping that it made: the same address, source and
 *    size. Wine unmaps and re-protects any page range of one.
 *  - RO knows R, RW and RX. Wine also wants inaccessible pages.
 *  - RO keeps a limited number of mappings for a program.
 *
 * This file keeps a record of each RO mapping with the permission of every
 * page. Pages that are not executable are mapped RW, which makes them
 * AliasCodeData; the process may then change them itself, between none, R and
 * RW, with svcSetMemoryPermission and without a request to RO. Only a change
 * to or from RX maps the record again. The physical pages are the source's, so
 * their contents stay.
 *
 * While a record is being mapped again its pages are absent, also those that
 * the caller did not name. The console reports no faults to this program, so a
 * thread that touches one then ends it: hold() stops the other threads for
 * that time. They may own any lock, malloc's included, so nothing between
 * hold() and release() allocates, frees or locks.
 *
 * The file has no Horizon types, so that tests/test_romap.c can run it against
 * a model of the kernel.
 */
#ifndef HORIZON_ROMAP_H
#define HORIZON_ROMAP_H

#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define ROMAP_PAGE ((size_t)0x1000)

/* Horizon's Perm_* values. */
enum { ROMAP_NONE = 0, ROMAP_R = 1, ROMAP_RW = 3, ROMAP_RX = 5 };

/* The layout of KaihenJitImageRange. */
struct romap_range
{
    uint64_t offset;
    uint64_t size;
    uint32_t permission;
    uint32_t reserved;
};

/* All return a Horizon result: 0 is success. */
struct romap_ops
{
    uint32_t (*map)( void *context, uintptr_t addr, uintptr_t source, size_t size,
                     const struct romap_range *ranges, size_t count );
    uint32_t (*unmap)( void *context, uintptr_t addr, uintptr_t source, size_t size );
    uint32_t (*protect)( void *context, uintptr_t addr, size_t size, uint32_t permission );
    void (*flush_data)( void *context, uintptr_t addr, size_t size );
    void (*invalidate_code)( void *context, uintptr_t addr, size_t size );
    /* Pages of a record that others may use go away, and are back. */
    void (*hold)( void *context, uintptr_t addr, size_t size, uintptr_t record, size_t record_size );
    void (*release)( void *context );
};

#define ROMAP_ERROR_MEMORY  0xd001u  /* the kernel's OutOfMemory */
#define ROMAP_ERROR_RANGE   0xd401u  /* the kernel's InvalidMemoryState */

struct romap_record
{
    uintptr_t addr, source;
    size_t size;
    unsigned char *perms;  /* one for each page */
};

struct romap
{
    const struct romap_ops *ops;
    void *context;
    struct romap_record *records;  /* sorted by address */
    size_t count, capacity;
    struct romap_range *ranges;    /* for the request being made */
    size_t range_room;
    size_t peak;
    uint64_t requests, remaps, light;  /* requests to RO; of those, for a new permission; none needed */
};

static inline void romap_init( struct romap *map, const struct romap_ops *ops, void *context )
{
    memset( map, 0, sizeof(*map) );
    map->ops = ops;
    map->context = context;
}

/* Index of the first record that ends after addr. */
static inline size_t romap_lower( const struct romap *map, uintptr_t addr )
{
    size_t low = 0, high = map->count;

    while (low < high)
    {
        size_t middle = low + (high - low) / 2;
        if (map->records[middle].addr + map->records[middle].size <= addr) low = middle + 1;
        else high = middle;
    }
    return low;
}

static inline struct romap_record *romap_find( struct romap *map, uintptr_t addr, size_t size )
{
    size_t index = romap_lower( map, addr );
    struct romap_record *record;

    if (index == map->count) return NULL;
    record = &map->records[index];
    if (record->addr > addr || size > record->size || addr - record->addr > record->size - size) return NULL;
    return record;
}

static inline int romap_reserve( struct romap *map, size_t extra )
{
    struct romap_record *records;
    size_t capacity = map->capacity ? map->capacity : 256;

    if (map->count + extra <= map->capacity) return 0;
    while (capacity < map->count + extra) capacity *= 2;
    if (!(records = realloc( map->records, capacity * sizeof(*records) ))) return -1;
    map->records = records;
    map->capacity = capacity;
    return 0;
}

static inline size_t romap_runs( const struct romap_record *record )
{
    size_t i, runs = 1;

    for (i = 1; i < record->size / ROMAP_PAGE; i++)
        runs += (record->perms[i] == ROMAP_RX) != (record->perms[i - 1] == ROMAP_RX);
    return runs;
}

/* Room for that many ranges, so that romap_establish need not allocate. */
static inline int romap_range_room( struct romap *map, size_t runs )
{
    struct romap_range *ranges;

    if (runs <= map->range_room) return 0;
    if (!(ranges = realloc( map->ranges, (runs + 64) * sizeof(*ranges) ))) return -1;
    map->ranges = ranges;
    map->range_room = runs + 64;
    return 0;
}

/* Maps a record with its pages' permissions. */
static inline uint32_t romap_establish( struct romap *map, const struct romap_record *record )
{
    const size_t pages = record->size / ROMAP_PAGE;
    struct romap_range *ranges;
    size_t i, start, count = 0;
    uint32_t rc;

    if (romap_range_room( map, romap_runs( record ) )) return ROMAP_ERROR_MEMORY;
    ranges = map->ranges;

    for (start = 0; start < pages; start = i)
    {
        const int exec = record->perms[start] == ROMAP_RX;

        for (i = start + 1; i < pages && (record->perms[i] == ROMAP_RX) == exec; i++) {}
        ranges[count].offset = start * ROMAP_PAGE;
        ranges[count].size = (i - start) * ROMAP_PAGE;
        ranges[count].permission = exec ? ROMAP_RX : ROMAP_RW;
        ranges[count].reserved = 0;
        count++;
    }
    /* The source is still accessible here, and it is where the bytes were
     * written or, after an unmap, where they can be reached. */
    for (i = 0; i < count; i++)
        if (ranges[i].permission == ROMAP_RX)
            map->ops->flush_data( map->context, record->source + ranges[i].offset, ranges[i].size );

    map->requests++;
    rc = map->ops->map( map->context, record->addr, record->source, record->size, ranges, count );
    if (!rc)
        for (i = 0; i < count; i++)
            if (ranges[i].permission == ROMAP_RX)
                map->ops->invalidate_code( map->context, record->addr + ranges[i].offset, ranges[i].size );
    if (rc) return rc;

    for (start = 0; start < pages; start = i)
    {
        const unsigned char perm = record->perms[start];

        for (i = start + 1; i < pages && record->perms[i] == perm; i++) {}
        if (perm == ROMAP_RX || perm == ROMAP_RW) continue;
        if ((rc = map->ops->protect( map->context, record->addr + start * ROMAP_PAGE,
                                     (i - start) * ROMAP_PAGE, perm )))
        {
            map->requests++;
            map->ops->unmap( map->context, record->addr, record->source, record->size );
            return rc;
        }
    }
    return 0;
}

static inline void romap_remove( struct romap *map, size_t index )
{
    free( map->records[index].perms );
    map->count--;
    memmove( map->records + index, map->records + index + 1, (map->count - index) * sizeof(*map->records) );
}

/* The caller made room. The map owns perms from here on. */
static inline void romap_insert( struct romap *map, uintptr_t addr, uintptr_t source, size_t size,
                                 unsigned char *perms )
{
    size_t index = romap_lower( map, addr );

    memmove( map->records + index + 1, map->records + index, (map->count - index) * sizeof(*map->records) );
    map->records[index].addr = addr;
    map->records[index].source = source;
    map->records[index].size = size;
    map->records[index].perms = perms;
    if (++map->count > map->peak) map->peak = map->count;
}

static inline int romap_valid( uintptr_t addr, size_t size )
{
    return size && !((addr | size) & (ROMAP_PAGE - 1)) && size <= UINTPTR_MAX - addr;
}

static inline uint32_t romap_map( struct romap *map, uintptr_t addr, uintptr_t source, size_t size,
                                  uint32_t permission )
{
    struct romap_record record = { addr, source, size, NULL };
    size_t index;
    uint32_t rc;

    if (!romap_valid( addr, size ) || !romap_valid( source, size )) return ROMAP_ERROR_RANGE;
    index = romap_lower( map, addr );
    if (index < map->count && map->records[index].addr < addr + size) return ROMAP_ERROR_RANGE;
    if (romap_reserve( map, 1 ) || !(record.perms = malloc( size / ROMAP_PAGE ))) return ROMAP_ERROR_MEMORY;
    memset( record.perms, (int)permission, size / ROMAP_PAGE );
    if ((rc = romap_establish( map, &record )))
    {
        free( record.perms );
        return rc;
    }
    romap_insert( map, addr, source, size, record.perms );
    return 0;
}

/* Changes pages of one record. */
static inline uint32_t romap_protect( struct romap *map, uintptr_t addr, size_t size, uint32_t permission )
{
    struct romap_record *record;
    unsigned char *before;
    size_t first, pages, i, start;
    uint32_t rc = 0;
    int exec, gone = 0;

    if (!romap_valid( addr, size ) || !(record = romap_find( map, addr, size ))) return ROMAP_ERROR_RANGE;
    first = (addr - record->addr) / ROMAP_PAGE;
    pages = size / ROMAP_PAGE;

    for (exec = permission == ROMAP_RX, i = 0; !exec && i < pages; i++)
        exec = record->perms[first + i] == ROMAP_RX;

    if (!exec)
    {
        /* The kernel takes a range of one permission at a time. */
        for (start = 0; start < pages; start = i)
        {
            const unsigned char old = record->perms[first + start];

            for (i = start + 1; i < pages && record->perms[first + i] == old; i++) {}
            if (old == permission) continue;
            if ((rc = map->ops->protect( map->context, addr + start * ROMAP_PAGE,
                                         (i - start) * ROMAP_PAGE, permission ))) return rc;
            memset( record->perms + first + start, (int)permission, i - start );
        }
        map->light++;
        return 0;
    }

    for (i = 0; i < pages && record->perms[first + i] == permission; i++) {}
    if (i == pages) return 0;

    /* A change of permission adds two runs at most. */
    if (romap_range_room( map, romap_runs( record ) + 2 ) || !(before = malloc( pages ))) return ROMAP_ERROR_MEMORY;
    memcpy( before, record->perms + first, pages );
    map->requests++;
    map->remaps++;
    map->ops->hold( map->context, addr, size, record->addr, record->size );
    if ((rc = map->ops->unmap( map->context, record->addr, record->source, record->size )))
    {
        map->ops->release( map->context );
        free( before );
        return rc;
    }
    memset( record->perms + first, (int)permission, pages );
    if ((rc = romap_establish( map, record )))
    {
        memcpy( record->perms + first, before, pages );
        gone = romap_establish( map, record ) != 0;
    }
    map->ops->release( map->context );
    /* Without its old mapping back the pages are gone, and so is the record. */
    if (gone) romap_remove( map, (size_t)(record - map->records) );
    free( before );
    return rc;
}

/* Unmaps pages of one record. What is left of it stays mapped as one or two
 * records of their own. */
static inline uint32_t romap_unmap( struct romap *map, uintptr_t addr, uintptr_t source, size_t size )
{
    struct romap_record *found, old, left = {0}, right = {0};
    size_t first, pages, tail;
    uint32_t rc;
    int gone;

    if (!romap_valid( addr, size ) || !(found = romap_find( map, addr, size )) ||
        found->source + (addr - found->addr) != source) return ROMAP_ERROR_RANGE;
    old = *found;
    first = (addr - old.addr) / ROMAP_PAGE;
    pages = size / ROMAP_PAGE;
    tail = old.size / ROMAP_PAGE - first - pages;

    /* Get all the memory first: a failure must leave the record as it was. */
    if (first)
    {
        if (!(left.perms = malloc( first ))) return ROMAP_ERROR_MEMORY;
        memcpy( left.perms, old.perms, first );
        left.addr = old.addr;
        left.source = old.source;
        left.size = first * ROMAP_PAGE;
    }
    if (tail)
    {
        if (!(right.perms = malloc( tail )))
        {
            free( left.perms );
            return ROMAP_ERROR_MEMORY;
        }
        memcpy( right.perms, old.perms + first + pages, tail );
        right.addr = addr + size;
        right.source = source + size;
        right.size = tail * ROMAP_PAGE;
    }
    if (romap_reserve( map, 1 ) || romap_range_room( map, romap_runs( &old ) ))
    {
        free( left.perms );
        free( right.perms );
        return ROMAP_ERROR_MEMORY;
    }

    map->requests++;
    if (left.perms || right.perms) map->ops->hold( map->context, addr, size, old.addr, old.size );
    if ((rc = map->ops->unmap( map->context, old.addr, old.source, old.size )))
    {
        if (left.perms || right.perms) map->ops->release( map->context );
        free( left.perms );
        free( right.perms );
        return rc;
    }

    if (left.perms && (rc = romap_establish( map, &left ))) goto restore;
    if (right.perms && (rc = romap_establish( map, &right )))
    {
        if (left.perms)
        {
            map->requests++;
            map->ops->unmap( map->context, left.addr, left.source, left.size );
        }
        goto restore;
    }

    if (left.perms || right.perms) map->ops->release( map->context );
    romap_remove( map, romap_lower( map, old.addr ) );
    if (left.perms) romap_insert( map, left.addr, left.source, left.size, left.perms );
    if (right.perms) romap_insert( map, right.addr, right.source, right.size, right.perms );
    return 0;

restore:  /* only with a part that is left, so the threads are held */
    gone = romap_establish( map, &old ) != 0;
    map->ops->release( map->context );
    free( left.perms );
    free( right.perms );
    if (gone) romap_remove( map, romap_lower( map, old.addr ) );
    return rc;
}

#endif /* HORIZON_ROMAP_H */
