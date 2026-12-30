# Made-up functions as Mono makes them. Each starts at a multiple of 0x100 from 0x10200 (FEX itself uses 0x10000).
.org 0x200
    mov $0x1111, %eax          # several pieces, one longer than one comparison
    test %ecx, %ecx
    jne 1f
    add $0x2222, %eax
1:  dec %ecx
    jnz 1b
    .rept 60
    add $0x1234567, %ebx
    .endr
    ret
.org 0x600
2:  dec %ecx                   # goes back to its own start
    jnz 2b
    mov $0x3333, %eax
    ret
.org 0x800
    mov $0x4444, %eax          # ends in a jump to another function
    add $0x28, %rsp
    movabs $0x17000, %r11
    jmp *%r11
.org 0x8000
    mov %rbx, 8(%rsp)          # mono_code_manager_reserve_align
    ret
.org 0x8100
    mov 0x30(%rsp), %rcx       # mono_arch_patch_callsite, after the change
    ret
.org 0x10000
