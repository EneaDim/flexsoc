/* RV32 bare-metal test fixture. Ibex fetches reset_base + 0x80.
 * Reserve the first 128 bytes for its vectored machine trap table.
 * No C runtime, semihosting, or simulator-specific instructions are needed.
 */
.section .vectors,"ax",@progbits
.option push
.option norvc
.option norelax
/* The linker places this section at the aligned ROM base. Do not align the
 * input section to 256 bytes: GNU tools may pad its size to that alignment,
 * overlapping the reset entry at ROM base + 0x80.
 */
.rept 32
    j trap
.endr
.option pop

.section .text.startup,"ax",@progbits
.globl _start
_start:
    /* Set stack and small-data pointer before any C call. */
    la sp, __stack_top
    .option push
    .option norelax
    la gp, __global_pointer$
    .option pop

    /* Disable interrupts until a test explicitly configures a handler. */
    csrw mie, zero
    la t0, __vectors_start
    ori t0, t0, 1
    csrw mtvec, t0

    /* Initialize the test signature before publishing any checkpoint. */
    la t0, __signature_start
    la t1, __signature_end
1:  bgeu t0, t1, 2f
    sw zero, 0(t0)
    addi t0, t0, 4
    j 1b

    /* Copy the initialized data image from ROM to its RAM VMA. */
2:  la t0, __data_load
    la t1, __data_start
    la t2, __data_end
3:  bgeu t1, t2, 4f
    lw t3, 0(t0)
    sw t3, 0(t1)
    addi t0, t0, 4
    addi t1, t1, 4
    j 3b

    /* Zero all BSS objects, including the volatile memory test buffers. */
4:  la t0, __bss_start
    la t1, __bss_end
5:  bgeu t0, t1, 6f
    sw zero, 0(t0)
    addi t0, t0, 4
    j 5b
6:  call main

    /* main publishes its result before returning. Hold the final state. */
7:  wfi
    j 7b

/* Unexpected traps are visible to the independent testbench even without
 * a working stack or UART. An interrupt-specific test can supply its handler.
 */
    .weak trap
trap:
    la t0, __signature_start
    csrr t1, mcause
    sw t1, 4(t0)
    csrr t1, mepc
    sw t1, 12(t0)
    li t1, 0xbad00002
    sw t1, 8(t0)
    j 7b
