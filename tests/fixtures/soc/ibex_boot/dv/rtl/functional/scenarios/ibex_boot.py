"""Observe real CPU execution through GPIO pins and an independent UART master."""
import logging

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, Testbench
from ._uart_peer import CLK, GPIO, TIMER, read as uart_read, write as uart_write
from ._uart_timing import BAUD, BIT_CYCLES

RAM = 0x20000000
LOG = logging.getLogger("cocotb.ibex_boot")


async def read(tb: Testbench, address, expected, *, error=False):
    """Log the actual UART operation before waiting for its serial response."""
    LOG.info("[IBEX] UART read 0x%08x (expect 0x%08x, error=%s)", address, expected, error)
    await uart_read(tb, address, expected, error=error, bit_cycles=BIT_CYCLES)
    LOG.info("[IBEX] UART read 0x%08x checked", address)


async def write(tb: Testbench, address, data, byte_enable=15):
    """Keep each serial write observable at the configured peer timing."""
    LOG.info("[IBEX] UART write 0x%08x = 0x%08x (be=0x%x)", address, data, byte_enable)
    await uart_write(tb, address, data, byte_enable=byte_enable, bit_cycles=BIT_CYCLES)
    LOG.info("[IBEX] UART write 0x%08x sent", address)


async def boot(tb: Testbench):
    """Reset and observe genuine IRQ and GPIO completion before serial traffic."""
    await tb.drive(CLK, uart_rx_i=1, gpio_i=0)
    LOG.info("[IBEX] Reset: 8 cycles")
    await tb.reset(cycles=8)
    # GPIO is written only by the firmware, never by the external serial master.
    LOG.info("[IBEX] Waiting for timer interrupt (max 100000 cycles)")
    await tb.wait_event(CLK, "timer_irq_o", 1, timeout_cycles=100000)
    LOG.info("[IBEX] Timer interrupt observed")
    LOG.info("[IBEX] Waiting for firmware GPIO completion (max 100000 cycles)")
    await tb.wait_event(CLK, "gpio_o", 5, timeout_cycles=100000)
    LOG.info("[IBEX] Firmware GPIO completion observed")
    await tb.check_signals(CLK, gpio_en_o=15, cpu_alert_o=0)
    LOG.info("[IBEX] Serial peer: %.1f baud, %d clocks per bit", BAUD, BIT_CYCLES)


async def profile(tb: Testbench):
    """Measure the actual bounded C workload via the independent serial master."""
    LOG.info("[IBEX] Reading workload counters through the serial master")
    cycles = await uart_read(tb, RAM + 32, None, bit_cycles=BIT_CYCLES)
    retired = await uart_read(tb, RAM + 36, None, bit_cycles=BIT_CYCLES)
    # The boot waits bound this workload to fewer than 200000 clock cycles.
    # Ibex is single issue: the retired instruction count cannot exceed cycles.
    tb.check_measurement("ibex.workload_cycles", cycles, minimum=1, maximum=200000)
    tb.check_measurement("ibex.workload_retired", retired, minimum=1, maximum=cycles or 1)
    if retired and cycles:
        LOG.info("[IBEX] C workload: cycles=%d retired=%d CPI=%.3f IPC=%.3f",
                 cycles, retired, cycles / retired, retired / cycles)


# Live DUT sequence: bind the actual hardware and execute the authored checks.
async def sequence(tb: Testbench) -> None:
    """Require a CPU-produced signature, independent GPIO state and reset recovery."""
    await boot(tb)
    # The UART master independently reads the firmware's actual RAM contents.
    await read(tb, RAM, 8)
    await read(tb, RAM + 4, 0)
    await read(tb, RAM + 8, 0x600D600D)
    await read(tb, RAM + 12, 0)
    await read(tb, RAM + 16, 1)  # real machine timer interrupt count
    await read(tb, RAM + 20, 3)  # ecall, load fault, ROM store fault
    await read(tb, RAM + 24, 1)  # timer stopped and checked by firmware
    await read(tb, RAM + 28, 7)  # store access fault
    await profile(tb)
    await read(tb, TIMER + 8, 0)
    await tb.check_signals(CLK, timer_irq_o=0)
    await read(tb, GPIO + 4, 0xF5)
    await read(tb, RAM + 0x4000, 0xFFFFFFFF, error=True)
    # Exercise the last legal RAM word and a byte-lane update independently.
    await write(tb, RAM + 0x3ffc, 0x11223344)
    await write(tb, RAM + 0x3ffc, 0xAABBCCDD, byte_enable=2)
    await read(tb, RAM + 0x3ffc, 0x1122CC44)
    await boot(tb)
    await read(tb, RAM + 8, 0x600D600D)
    await read(tb, RAM + 16, 1)
    await tb.check_signals(CLK, gpio_o=5, gpio_en_o=15, cpu_alert_o=0)
    LOG.info("[IBEX] Reset recovery checks completed")


# Scenario contract: construct the plan without starting a simulator.
def build(seed=1):
    """Use the existing native RTest runtime, scoreboard and artifact producers."""
    return Scenario("ibex_boot", sequence, timeout_us=30000, seed=seed)
