"""Pin-level UART framing and named CSR checkpoints, independent of bus timing."""
import random
from flexsoc.tasks.dv.rtl.functional.tests import Scenario
from uart_model import BIT_CYCLES, NCO, HostRequest, HostResponse, uart_frame

CLK = "clk_i"
# External peer uses the nominal reset baud, independently of the RTL NCO.
BOOT_BIT_CYCLES = round(100_000_000 / 115_200)
REQUESTS = {
    "host_read": HostRequest(0x10000040, byte_enable=5),
    "host_write": HostRequest(0x10000080, write=True, data=0x12345678),
    "host_alignment": HostRequest(0x10000043),
    "host_byte_enable": HostRequest(0x10000080, write=True, data=0xa5a55a5a, byte_enable=5),
}


async def prepare(ctx, flags):
    # The generic TB initializes pins to zero. Set serial idle before resetting
    # the receiver, so initialization cannot become an unintended start bit.
    await ctx.drive(CLK, rx_i=1, gnt_i=0, valid_i=0, rdata_i=0, err_i=0)
    await ctx.reset(cycles=8)
    await ctx.wait_cycles(CLK, 8)
    await ctx.write("", "CTRL", NCO << 16 | flags)
    await ctx.write("", "FIFO_CTRL", 3)
    await ctx.wait_cycles(CLK, BIT_CYCLES)
    await ctx.check("", "CTRL", NCO << 16 | flags)


async def send_frame(ctx, byte, *, bit_cycles=BIT_CYCLES, **framing):
    for bit in uart_frame(byte, **framing):
        await ctx.drive(CLK, rx_i=bit)
        await ctx.wait_cycles(CLK, bit_cycles)
    await ctx.drive(CLK, rx_i=1)
    await ctx.wait_cycles(CLK, bit_cycles)


async def receive_frame(ctx, byte, *, bit_cycles=BIT_CYCLES, **framing):
    # Detect the real start edge, then sample the middle of every serial cell.
    await ctx.wait_event(CLK, "tx_o", 0, timeout_cycles=max(1024, 2 * bit_cycles))
    await ctx.wait_cycles(CLK, bit_cycles // 2 - 1)
    for index, bit in enumerate(uart_frame(byte, **framing)):
        if index:
            await ctx.wait_cycles(CLK, bit_cycles - 1)
        await ctx.check_signals(CLK, tx_o=bit)


async def check_rx(ctx, values):
    await ctx.wait_cycles(CLK, 2 * BIT_CYCLES)
    await ctx.check("", "FIFO_STATUS", len(values) << 16, mask=0xff0000)
    for byte in values:
        await ctx.check("", "RDATA", byte, mask=0xff)
    await ctx.check("", "FIFO_STATUS", 0, mask=0xff0000)


async def line_loopback(ctx):
    await prepare(ctx, 0x23)
    for bit in (1, 0, 1, 0, 1):
        await ctx.drive(CLK, rx_i=bit)
        await ctx.check_signals(CLK, tx_o=bit)
        await ctx.wait_cycles(CLK, 6)
    await ctx.reset(cycles=8)
    await ctx.wait_cycles(CLK, 8)
    await ctx.check("", "FIFO_STATUS", 0)
    await ctx.check("", "STATUS", 0x3c, mask=0x3f)
    await ctx.check_signals(CLK, req_o=0, addr_o=0, we_o=0, wdata_o=0, be_o=0, cio_tx_en_o=1)


async def host_command(ctx, command, *, bit_cycles=BIT_CYCLES,
                       response=HostResponse(0x12345678, True)):
    for byte in command.encode():
        await send_frame(ctx, byte, bit_cycles=bit_cycles)
    await ctx.wait_event(CLK, "req_o", 1, timeout_cycles=256)
    for _ in range(4):
        await ctx.check_signals(CLK, req_o=1, **command.bus_outputs())
    await ctx.drive(CLK, gnt_i=1)
    await ctx.wait_cycles(CLK, 1)
    await ctx.drive(CLK, gnt_i=0)
    await ctx.check_signals(CLK, req_o=0)
    # Return a separate fabric response, never a same-cycle grant/response.
    await ctx.wait_cycles(CLK, 4)
    async def reply():
        await ctx.drive(CLK, valid_i=1, rdata_i=response.data, err_i=int(response.error))
        await ctx.wait_cycles(CLK, 1)
        await ctx.drive(CLK, valid_i=0)
    if command.write:
        await reply()
        for _ in range(12 * bit_cycles):
            await ctx.check_signals(CLK, req_o=0, tx_o=1)
    else:
        async def receive():
            for byte in response.encode():
                await receive_frame(ctx, byte, bit_cycles=bit_cycles)
        await ctx.parallel(reply(), receive())
        await ctx.check_signals(CLK, req_o=0, tx_o=1)


def make(name, seed):
    host = name.startswith("host_")

    async def sequence(ctx):
        if name in ("smoke", "line_loopback"):
            await line_loopback(ctx)
        elif name == "tx_serial":
            await prepare(ctx, 0xc3)
            async def send():
                await ctx.write("", "WDATA", 0xa5)
            await ctx.parallel(send(), receive_frame(ctx, 0xa5, parity=True, odd=True))
            await ctx.poll("", "STATUS", 0xc, mask=0xc)
        elif name in ("corners", "rx_fifo", "random_seed_1", "random_seed_2", "noise_filter"):
            filtered = name.startswith("random") or name == "noise_filter"
            await prepare(ctx, 7 if filtered else 3)
            if name.startswith("random"):
                rng = random.Random("uart:random:rx" if name[-1] == "1" else "uart:random:rx:2")
                values = [rng.getrandbits(8) for _ in range(4)]
            elif name == "noise_filter":
                await ctx.drive(CLK, rx_i=0)
                await ctx.wait_cycles(CLK, 1)
                await ctx.drive(CLK, rx_i=1)
                await ctx.wait_cycles(CLK, 64)
                values = [0xa6]
            else:
                values = [0x00, 0xff, 0x55, 0xaa]
            for byte in values:
                await send_frame(ctx, byte)
            await check_rx(ctx, values)
        elif name in ("reconfig", "parity_reconfig"):
            await prepare(ctx, 0x13)
            await ctx.write("", "WDATA", 0x5a)
            await ctx.poll("", "FIFO_STATUS", 1 << 16, mask=0xff0000, timeout_cycles=512)
            await check_rx(ctx, [0x5a])
            await ctx.write("", "CTRL", NCO << 16 | 0xd3)
            await ctx.check("", "CTRL", NCO << 16 | 0xd3)
            await ctx.write("", "WDATA", 0xc3)
            await ctx.poll("", "FIFO_STATUS", 1 << 16, mask=0xff0000, timeout_cycles=512)
            await check_rx(ctx, [0xc3])
            await ctx.check_signals(CLK, tx_o=1)
        elif name in ("parity_error", "framing_error"):
            await prepare(ctx, 0xc3 if name == "parity_error" else 3)
            if name == "parity_error":
                await send_frame(ctx, 0x5a, parity=True, odd=True, bad_parity=True)
                await check_rx(ctx, [])
                await send_frame(ctx, 0xc3, parity=True, odd=True)
            else:
                for bit in (*uart_frame(0x55)[:-1], 0):
                    await ctx.drive(CLK, rx_i=bit)
                    await ctx.wait_cycles(CLK, BIT_CYCLES)
                await ctx.drive(CLK, rx_i=1)
                await ctx.wait_cycles(CLK, 2 * BIT_CYCLES)
                await check_rx(ctx, [])
                await send_frame(ctx, 0xc3)
            await check_rx(ctx, [0xc3])
        elif name == "fifo_reset":
            # Keep TX disabled while proving independently triggered FIFO clears.
            await prepare(ctx, 2)
            await send_frame(ctx, 0x6d)
            await ctx.write("", "WDATA", 0x12)
            await ctx.write("", "WDATA", 0x34)
            # WDATA.qe is registered; the FIFO consumes it on the next edge.
            await ctx.wait_cycles(CLK, 1)
            await ctx.check("", "FIFO_STATUS", 0x10002)
            await ctx.write("", "FIFO_CTRL", 1)
            # FIFO_CTRL.qe is registered too; observe after the clear edge.
            await ctx.wait_cycles(CLK, 1)
            await ctx.check("", "FIFO_STATUS", 2)
            await ctx.write("", "FIFO_CTRL", 2)
            await ctx.wait_cycles(CLK, 1)
            await ctx.check("", "FIFO_STATUS", 0)
        elif name == "auto_toggle":
            await prepare(ctx, 3)
            for value in (0x55550004, 0xaaaa00c0, 0x80000003):
                await ctx.write("", "CTRL", value)
                await ctx.check("", "CTRL", value)
        elif name == "host_ownership":
            await prepare(ctx, 3)
            await ctx.write("", "WDATA", 0x55)
            await ctx.wait_cycles(CLK, 32)
            await ctx.check_signals(CLK, tx_o=1, req_o=0)
            await ctx.check("", "FIFO_STATUS", 0)
            # First command byte remains pending or is consumed only by the bridge.
            # A non-SOF byte remains in the legacy parser's idle RX FIFO.
            await send_frame(ctx, 0x3c)
            await ctx.check("", "FIFO_STATUS", 1 << 16)
            await ctx.check("", "RDATA", 0)
            await ctx.check("", "FIFO_STATUS", 1 << 16)
            await ctx.write("", "FIFO_CTRL", 1)
            # FIFO_CTRL.qe is registered too; observe after the clear edge.
            await ctx.wait_cycles(CLK, 1)
            await ctx.check("", "FIFO_STATUS", 0)
            for byte in HostRequest(0x10000040).encode():
                await send_frame(ctx, byte)
            await ctx.wait_event(CLK, "req_o", 1)
            await ctx.check_signals(CLK, req_o=1, addr_o=0x10000040)
            await ctx.reset(cycles=8)
            await ctx.wait_cycles(CLK, 8)
            await ctx.check_signals(CLK, req_o=0, we_o=0, addr_o=0, cio_tx_en_o=1)
        elif name == "host_boot":
            # No device CSR transaction: the serial peer is the only master.
            await ctx.drive(CLK, rx_i=1, gnt_i=0, valid_i=0, rdata_i=0, err_i=0)
            await ctx.reset(cycles=8)
            await ctx.wait_cycles(CLK, 8)
            await ctx.check_signals(CLK, tx_o=1, req_o=0)
            address, data = 0x10000080, 0x76543210
            response = HostResponse(data, False)
            await host_command(ctx, HostRequest(address, write=True, data=data),
                               bit_cycles=BOOT_BIT_CYCLES, response=response)
            await host_command(ctx, HostRequest(address),
                               bit_cycles=BOOT_BIT_CYCLES, response=response)
        elif host:
            await prepare(ctx, 3)
            await host_command(ctx, REQUESTS[name])
        else:
            raise ValueError(name)

    return Scenario(name, sequence, rtl_parameters={"EnableHost": int(host)},
                    seed=seed, timeout_us=5000 if name == "host_boot" else 1000)
