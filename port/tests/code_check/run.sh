#!/bin/bash
# run.sh <CodeSizeValidation> <llvm bin folder> <folder to work in>
here="$(cd "$(dirname "$0")" && pwd)"; cd "$3" || exit 1
as "$here/guest.s" -o g.o && objcopy -O binary g.o guest.bin || exit 1
python3 -c 'import struct; open("empty.bin","wb").write(struct.pack("<7Q",64,0,0,0,0,0,0))'
: > code.bin
timeout 60 "$1" empty.bin > run.txt 2>&1 || exit 1
timeout 60 python3 "$here/check.py" code.bin guest.bin "$2"
