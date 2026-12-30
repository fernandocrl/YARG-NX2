#!/bin/bash
# Autorun's own fd cache test, for a table of 8,192 places (src/open_files.c) in place of 1,024.   check_file_fd_cache.sh <autorun>
set -e
t="$1/horizon-wine/tests/check_file_fd_cache_8192.py"; trap 'rm -f "$t"' EXIT
sed -e 's/{ 1024, 1024 }/{ 8192, 8192 }/' -e 's/fd < 1024/fd < 8192/' "$1/horizon-wine/tests/check_file_fd_cache.py" > "$t"
[ "$(diff "$t" "$1/horizon-wine/tests/check_file_fd_cache.py" | grep -c '^<')" = 2 ]
python3 "$t"
