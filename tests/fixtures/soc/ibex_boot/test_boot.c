/* Independent bare-metal smoke checks. The testbench must observe both the
 * signature writes and actual instruction/data bus activity, not only PASS.
 */
#include <stdint.h>
#include "soc.h"
#include "gpio_regs.h"
#include "rv_timer_regs.h"
#include "uart_regs.h"
#include GPIO_DRIVER_HEADER
#include RV_TIMER_DRIVER_HEADER
#include UART_DRIVER_HEADER

/* Driver declarations come from the selected imported package headers. */
static gpio_device_t gpio;
static rv_timer_device_t timer;
static uart_device_t uart;

struct test_signature {
    uint32_t phase;
    uint32_t detail;
    uint32_t result;
    uint32_t trap_pc;
    uint32_t irq_count;
    uint32_t exception_count;
    uint32_t timer_checked;
    uint32_t last_cause;
    uint32_t cycles;
    uint32_t retired;
};
/* The BSP reserves the authored object and clears it on every reset. */
static volatile struct test_signature signature
    __attribute__((section(".signature"), used, aligned(4)));
#define SIGNATURE signature
_Static_assert(sizeof(struct test_signature) == 40, "UART signature layout");
#define PASS 0x600d600du
#define FAIL 0xbad00001u

static volatile uint32_t initialized = 0x12345678u;
static volatile uint32_t zeroed;
static volatile uint32_t words[64];
static volatile uint16_t halves[32];
static volatile uint8_t bytes[64];
static volatile union {
    uint32_t word;
    uint16_t half[2];
    uint8_t byte[4];
} lanes;

static int fail(uint32_t detail)
{
    SIGNATURE.detail = detail;
    SIGNATURE.result = FAIL;
    return 1;
}

/* The volatile stack array and noinline boundary exercise real call frames. */
__attribute__((noinline)) static uint32_t compute(uint32_t a, uint32_t b)
{
    volatile uint32_t stack[4] = {a, b, a * b, a / b};
    return (stack[0] ^ stack[1]) + stack[2] + stack[3];
}

/* Raw readbacks remain independent of the functional driver operations. */
#define TIMER_REG(offset) (*(volatile uint32_t *)(SOC_TIMER0_BASE + (offset)))
#define MACHINE_TIMER_IRQ 0x80000007u
static volatile uint32_t expected_exception;

/* The compiler emits a machine-mode trap prologue and mret, preserving the
 * interrupted application registers. The vector table jumps to this symbol.
 */
__attribute__((interrupt("machine"))) void trap(void)
{
    uint32_t cause, pc;
    __asm__ volatile ("csrr %0, mcause" : "=r"(cause));
    __asm__ volatile ("csrr %0, mepc" : "=r"(pc));
    SIGNATURE.last_cause = cause;
    if (cause == MACHINE_TIMER_IRQ) {
        /* Stop the source before clearing the W1C interrupt state. */
        uint32_t control = rv_timer_read32(&timer, RV_TIMER_CTRL_REG_OFFSET);
        rv_timer_write32(&timer, RV_TIMER_CTRL_REG_OFFSET,
                         control & ~(UINT32_C(1) << RV_TIMER_CTRL_ACTIVE_0_BIT));
        rv_timer_write32(&timer, RV_TIMER_INTR_ENABLE0_REG_OFFSET, 0u);
        /* W1C: write only the pending bit, without an implicit read. */
        rv_timer_write32(&timer, RV_TIMER_INTR_STATE0_REG_OFFSET,
                         UINT32_C(1) << RV_TIMER_INTR_STATE0_IS_0_BIT);
        SIGNATURE.irq_count++;
        return;
    }
    if (expected_exception != 0u && cause == expected_exception) {
        /* The faulting instructions below are explicitly 32-bit wide. */
        expected_exception = 0u;
        SIGNATURE.exception_count++;
        __asm__ volatile ("csrw mepc, %0" :: "r"(pc + 4u) : "memory");
        return;
    }
    SIGNATURE.trap_pc = pc;
    SIGNATURE.detail = cause;
    SIGNATURE.result = 0xbad00002u;
    for (;;)
        __asm__ volatile ("wfi");
}

static int test_timer(void)
{
    /* The timer is wired directly to Ibex's machine timer interrupt input.
     * Exercise prescaler, counter, compare and real exception return.
     */
    const uint32_t active = UINT32_C(1) << RV_TIMER_CTRL_ACTIVE_0_BIT;
    uint32_t control = rv_timer_read32(&timer, RV_TIMER_CTRL_REG_OFFSET) & ~active;
    rv_timer_write32(&timer, RV_TIMER_CTRL_REG_OFFSET, control);
    rv_timer_write32(&timer, RV_TIMER_CFG0_REG_OFFSET,
                     (3u << RV_TIMER_CFG0_PRESCALE_OFFSET) |
                     (1u << RV_TIMER_CFG0_STEP_OFFSET));
    rv_timer_write32(&timer, RV_TIMER_TIMER_V0_REG_OFFSET, 0u);
    rv_timer_write32(&timer, RV_TIMER_COMPARE_V0_REG_OFFSET, 128u);
    rv_timer_write32(&timer, RV_TIMER_INTR_STATE0_REG_OFFSET,
                     UINT32_C(1) << RV_TIMER_INTR_STATE0_IS_0_BIT);
    rv_timer_write32(&timer, RV_TIMER_INTR_ENABLE0_REG_OFFSET,
                     UINT32_C(1) << RV_TIMER_INTR_ENABLE0_IE_0_BIT);
    __asm__ volatile ("csrs mie, %0" :: "r"(1u << 7) : "memory");
    __asm__ volatile ("csrsi mstatus, 8" ::: "memory");
    rv_timer_write32(&timer, RV_TIMER_CTRL_REG_OFFSET, control | active);
    for (uint32_t i = 0; i < 4096u && SIGNATURE.irq_count == 0u; ++i)
        __asm__ volatile ("nop");
    __asm__ volatile ("csrci mstatus, 8" ::: "memory");
    __asm__ volatile ("csrc mie, %0" :: "r"(1u << 7) : "memory");
    if (SIGNATURE.irq_count != 1u || SIGNATURE.last_cause != MACHINE_TIMER_IRQ)
        return fail(0x601u);
    uint32_t stopped = rv_timer_read32(&timer, RV_TIMER_TIMER_V0_REG_OFFSET);
    if (stopped < 128u || TIMER_REG(RV_TIMER_INTR_STATE0_REG_OFFSET) != 0u ||
            TIMER_REG(RV_TIMER_CTRL_REG_OFFSET) != 0u)
        return fail(0x602u);
    for (uint32_t i = 0; i < 32u; ++i)
        __asm__ volatile ("nop");
    if (TIMER_REG(RV_TIMER_TIMER_V0_REG_OFFSET) != stopped)
        return fail(0x603u);
    SIGNATURE.timer_checked = 1u;
    return 0;
}

static int test_exceptions(void)
{
    /* Each expected exception must return to the next instruction. A normal
     * bus completion or an unexpected cause leaves the test failed.
     */
    expected_exception = 11u;
    __asm__ volatile ("ecall" ::: "memory");
    if (expected_exception != 0u || SIGNATURE.exception_count != 1u)
        return fail(0x701u);
    expected_exception = 5u;
    uint32_t ignored;
    __asm__ volatile (".option push\n.option norvc\nlw %0, 0(%1)\n.option pop"
                      : "=r"(ignored) : "r"(SOC_RAM_BASE + SOC_RAM_SIZE) : "memory");
    if (expected_exception != 0u || SIGNATURE.exception_count != 2u)
        return fail(0x702u);
    /* The ROM must reject a store and preserve its original instruction. */
    volatile uint32_t *rom = (volatile uint32_t *)SOC_ROM_BASE;
    uint32_t first = *rom;
    expected_exception = 7u;
    __asm__ volatile (".option push\n.option norvc\nsw %0, 0(%1)\n.option pop"
                      :: "r"(~first), "r"(rom) : "memory");
    if (expected_exception != 0u || SIGNATURE.exception_count != 3u || *rom != first)
        return fail(0x703u);
    return 0;
}

int main(void)
{
    /* Count the bounded C workload, excluding startup and idle serial checks.
     * Unsigned deltas are sufficient for this sub-2^32-cycle test.
     * CSR reads have a small, included boundary cost.
     */
    uint32_t start_cycles, start_retired;
    __asm__ volatile ("csrr %0, mcycle\ncsrr %1, minstret"
                      : "=r"(start_cycles), "=r"(start_retired) :: "memory");
    gpio_init(&gpio, SOC_GPIO0_BASE);
    rv_timer_init(&timer, SOC_TIMER0_BASE);
    uart_init(&uart, SOC_UART0_BASE);
    SIGNATURE.phase = 1;
    if (initialized != 0x12345678u || zeroed != 0u)
        return fail(0x101u);
    for (uint32_t i = 0; i < 64; ++i)
        if (words[i] != 0u || bytes[i] != 0u)
            return fail(0x102u + i);
    for (uint32_t i = 0; i < 32; ++i)
        if (halves[i] != 0u)
            return fail(0x180u + i);

    SIGNATURE.phase = 2;
    volatile uint32_t a = 37u, b = 5u;
    if (compute(a, b) != ((37u ^ 5u) + 185u + 7u))
        return fail(0x201u);
    volatile int32_t negative = -9;
    if (negative >= 0 || (a << 3) != 296u || (a >> 2) != 9u)
        return fail(0x202u);

    SIGNATURE.phase = 3;
    /* Distinct indices and complementary patterns detect aliasing and data loss. */
    for (uint32_t i = 0; i < 64; ++i) {
        words[i] = 0xa5a50000u ^ (i * 0x10203u);
        bytes[i] = (uint8_t)(i ^ 0x5au);
        if (i < 32)
            halves[i] = (uint16_t)(0x5a00u | i);
    }
    for (uint32_t i = 64; i-- > 0;) {
        if (words[i] != (0xa5a50000u ^ (i * 0x10203u)) || bytes[i] != (uint8_t)(i ^ 0x5au))
            return fail(0x300u + i);
        if (i < 32 && halves[i] != (uint16_t)(0x5a00u | i))
            return fail(0x380u + i);
    }

    SIGNATURE.phase = 4;
    /* Exercise byte enables, little-endian lanes and preservation of neighbors. */
    lanes.word = 0x11223344u;
    lanes.byte[1] = 0xaau;
    if (lanes.word != 0x1122aa44u)
        return fail(0x401u);
    lanes.half[1] = 0xbeefu;
    if (lanes.word != 0xbeefaa44u || lanes.byte[0] != 0x44u)
        return fail(0x402u);

    /* The UART host owns its FIFOs. Configure only its baud-rate field using
     * the imported CSR definitions, before the testbench sends any frame.
     * This is repeated on reset; no testbench writes internal RTL state.
     */
    const uint32_t nco_mask = UART_CTRL_NCO_MASK << UART_CTRL_NCO_OFFSET;
    const uint32_t nco_field = (uint32_t)TEST_UART_NCO << UART_CTRL_NCO_OFFSET;
    uint32_t uart_control = uart_read32(&uart, UART_CTRL_REG_OFFSET);
    uart_write32(&uart, UART_CTRL_REG_OFFSET, (uart_control & ~nco_mask) | nco_field);
    if ((uart_read32(&uart, UART_CTRL_REG_OFFSET) & nco_mask) != nco_field)
        return fail(0x801u);

    SIGNATURE.phase = 5;
    if (test_timer() != 0)
        return 1;
    SIGNATURE.phase = 6;
    if (test_exceptions() != 0)
        return 1;
    SIGNATURE.phase = 7;
    /* Drive real GPIO outputs using the register definitions of the imported IP.
     * Cocotb independently checks the pins, then reads the signature via UART.
     */
    volatile uint32_t *gpio_direct = (volatile uint32_t *)(SOC_GPIO0_BASE + GPIO_DIRECT_REG_OFFSET);
    gpio_write32(&gpio, GPIO_DIRECT_REG_OFFSET,
                 (5u << GPIO_DIRECT_GPIO_O_OFFSET) |
                 (GPIO_DIRECT_GPIO_OE_MASK << GPIO_DIRECT_GPIO_OE_OFFSET));
    if ((*gpio_direct & 0xffu) != 0xf5u)
        return fail(0x501u);

    uint32_t end_cycles, end_retired;
    __asm__ volatile ("csrr %0, minstret\ncsrr %1, mcycle"
                      : "=r"(end_retired), "=r"(end_cycles) :: "memory");
    SIGNATURE.cycles = end_cycles - start_cycles;
    SIGNATURE.retired = end_retired - start_retired;
    SIGNATURE.phase = 8;
    SIGNATURE.detail = 0u;
    SIGNATURE.result = PASS;
    return 0;
}
