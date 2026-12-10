"""Exercise the real serial master, generated decoder and released peripherals."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario

CLK = "clk_i"
BIT_CYCLES = round(100_000_000 / 115_200)
GPIO = 0x80000000
TIMER = 0x80001000


def frame(byte):
    """Return the external peer's 8N1 frame, least significant bit first."""
    return (0, *(byte >> bit & 1 for bit in range(8)), 1)


async def send(ctx, payload, *, bit_cycles=BIT_CYCLES):
    """Drive only the real UART RX pin, with one idle bit between frames."""
    for byte in payload:
        for bit in frame(byte):
            await ctx.drive(CLK, uart_rx_i=bit)
            await ctx.wait_cycles(CLK, bit_cycles)
        await ctx.drive(CLK, uart_rx_i=1)
        await ctx.wait_cycles(CLK, bit_cycles)


async def receive(ctx, payload, *, bit_cycles=BIT_CYCLES):
    """Check known bytes or sample unknown bytes, always checking 8N1 framing.

    None marks an unknown data byte, never an unchecked header or stop bit.
    Known responses retain the original independent bit-by-bit checks.
    """
    observed = bytearray()
    for index, byte in enumerate(payload):
        await ctx.wait_event(CLK, "uart_tx_o", 0,
                             timeout_cycles=(100 if index == 0 else 3) * bit_cycles)
        await ctx.wait_cycles(CLK, bit_cycles // 2 - 1)
        value = 0
        bits = frame(byte) if byte is not None else (0, *([None] * 8), 1)
        for offset, bit in enumerate(bits):
            if offset:
                await ctx.wait_cycles(CLK, bit_cycles - 1)
            if bit is None:
                sample = await ctx.sample(CLK, "uart_tx_o")
                value |= sample["uart_tx_o"] << (offset - 1)
            else:
                await ctx.check_signals(CLK, uart_tx_o=bit)
        observed.append(value if byte is None else byte)
    return bytes(observed)


async def write(ctx, address, data, byte_enable=15, *, bit_cycles=BIT_CYCLES):
    """Send a write; the released bridge intentionally has no serial write ACK."""
    await send(ctx, [0xA5, 1, byte_enable, *address.to_bytes(4, "little"),
                     *data.to_bytes(4, "little")], bit_cycles=bit_cycles)
    await ctx.wait_cycles(CLK, 64)
    await ctx.check_signals(CLK, uart_tx_o=1)


async def read(ctx, address, expected, *, error=False, bit_cycles=BIT_CYCLES):
    """Read a serial response; None requests an observed word instead of a known value."""
    data = [None] * 4 if expected is None else expected.to_bytes(4, "big")
    response = bytearray()

    async def collect():
        """Collect actual bytes without changing the concurrent peer protocol."""
        response.extend(await receive(ctx, [0x5A, 1, 0, int(error), *data],
                                      bit_cycles=bit_cycles))

    await ctx.parallel(send(ctx, [0xA5, 0, 15, *address.to_bytes(4, "little")], bit_cycles=bit_cycles),
                       collect())
    await ctx.wait_cycles(CLK, bit_cycles)
    return int.from_bytes(response[4:], "big")


async def sequence(ctx):
    """Boot without CSR initialization, exercise GPIO, timer and decode boundaries."""
    await ctx.drive(CLK, uart_rx_i=1, gpio_i=0)
    await ctx.reset(cycles=8)
    await ctx.wait_cycles(CLK, 8)
    await read(ctx, GPIO + 4, 0)
    await write(ctx, GPIO + 4, 0xF5)
    await ctx.check_signals(CLK, gpio_o=5, gpio_en_o=15)
    await read(ctx, GPIO + 4, 0xF5)
    await write(ctx, GPIO + 4, 0xA3, byte_enable=1)
    await ctx.check_signals(CLK, gpio_o=3, gpio_en_o=10)
    await read(ctx, GPIO + 4, 0xA3)
    await write(ctx, GPIO + 8, 0x100)
    await ctx.drive(CLK, gpio_i=1)
    await ctx.wait_event(CLK, "gpio_irq_o", 1, timeout_cycles=1024)
    await ctx.check_signals(CLK, gpio_irq_o=1)
    await read(ctx, GPIO, 1)
    await ctx.drive(CLK, gpio_i=0)
    await ctx.wait_event(CLK, "gpio_irq_o", 0, timeout_cycles=1024)
    await write(ctx, TIMER + 0x18, 10)
    await write(ctx, TIMER + 4, 1)
    await write(ctx, TIMER, 1)
    await ctx.wait_event(CLK, "timer_irq_o", 1, timeout_cycles=1024)
    await ctx.check_signals(CLK, timer_irq_o=1)
    await read(ctx, TIMER + 8, 1)
    # First byte outside the GPIO aperture must not alias its local registers.
    await read(ctx, GPIO + 0x10, 0xFFFFFFFF, error=True)
    await read(ctx, GPIO + 4, 0xA3)
    await ctx.reset(cycles=8)
    await ctx.wait_cycles(CLK, 8)
    await ctx.check_signals(CLK, gpio_o=0, gpio_en_o=0, timer_irq_o=0)
    await read(ctx, GPIO + 4, 0)


def build(seed=1):
    """Return the native system scenario for either supported pipeline profile."""
    return Scenario("host_system", sequence, timeout_us=20000, seed=seed)
