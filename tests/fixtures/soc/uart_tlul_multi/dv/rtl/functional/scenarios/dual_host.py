"""Exercise two actual UART masters sharing the generated TL-UL fabric."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, Testbench

CLK = "clk_i"
BIT_CYCLES = round(100_000_000 / 115_200)
GPIO = 0x80000000
TIMER = 0x80001000


def frame(byte):
    """Return the external UART peer's 8N1 frame, least significant bit first."""
    return (0, *(byte >> bit & 1 for bit in range(8)), 1)


async def send(tb: Testbench, prefix, payload):
    """Drive only the selected real serial input."""
    for byte in payload:
        for bit in frame(byte):
            await tb.drive(CLK, **{f"{prefix}_rx_i": bit})
            await tb.wait_cycles(CLK, BIT_CYCLES)
        await tb.drive(CLK, **{f"{prefix}_rx_i": 1})
        await tb.wait_cycles(CLK, BIT_CYCLES)


async def receive(tb: Testbench, prefix, payload):
    """Check every response bit on the correct master's serial output."""
    tx = f"{prefix}_tx_o"
    for index, byte in enumerate(payload):
        await tb.wait_event(CLK, tx, 0, timeout_cycles=(100 if index == 0 else 3) * BIT_CYCLES)
        await tb.wait_cycles(CLK, BIT_CYCLES // 2 - 1)
        for offset, bit in enumerate(frame(byte)):
            if offset:
                await tb.wait_cycles(CLK, BIT_CYCLES - 1)
            await tb.check_signals(CLK, **{tx: bit})


async def write(tb: Testbench, prefix, address, data):
    """Send a real serial write; the UART bridge has no write acknowledgment."""
    await send(tb, prefix, [0xA5, 1, 15, *address.to_bytes(4, "little"), *data.to_bytes(4, "little")])
    await tb.wait_cycles(CLK, 64)


async def read(tb: Testbench, prefix, address, expected, *, error=False):
    """Verify response ownership through the actual UART framing and error byte."""
    await tb.parallel(send(tb, prefix, [0xA5, 0, 15, *address.to_bytes(4, "little")]),
                       receive(tb, prefix, [0x5A, 1, 0, int(error), *expected.to_bytes(4, "big")]))
    await tb.wait_cycles(CLK, BIT_CYCLES)


# Live DUT sequence: bind the actual hardware and execute the authored checks.
async def sequence(tb: Testbench) -> None:
    """Exercise simultaneous traffic, contention, decode errors and reset recovery."""
    await tb.drive(CLK, uart_rx_i=1, uart1_rx_i=1, gpio_i=0)
    await tb.reset(cycles=8)
    await tb.wait_cycles(CLK, 8)
    # Independent devices: write concurrently, then observe their distinct values.
    await tb.parallel(write(tb, "uart", GPIO + 4, 0xF5), write(tb, "uart1", TIMER + 0x18, 10))
    await tb.check_signals(CLK, gpio_o=5, gpio_en_o=15)
    await tb.parallel(read(tb, "uart", GPIO + 4, 0xF5), read(tb, "uart1", TIMER + 0x18, 10))
    # Shared device: simultaneous reads of different registers cannot swap responses.
    await tb.parallel(read(tb, "uart", GPIO + 4, 0xF5), read(tb, "uart1", GPIO, 0))
    # An error from one host must not poison the other host's successful response.
    await tb.parallel(read(tb, "uart", GPIO + 0x10, 0xFFFFFFFF, error=True),
                       read(tb, "uart1", GPIO + 4, 0xF5))
    await tb.reset(cycles=8)
    await tb.wait_cycles(CLK, 8)
    await tb.check_signals(CLK, gpio_o=0, gpio_en_o=0)
    await tb.parallel(read(tb, "uart", GPIO + 4, 0), read(tb, "uart1", GPIO + 4, 0))


# Scenario contract: construct the plan without starting a simulator.
def build(seed=1):
    """Return the authored scenario for direct and buffered hardware."""
    return Scenario("dual_host", sequence, timeout_us=20000, seed=seed)
