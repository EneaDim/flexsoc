"""Pin-level UART framing and named CSR checkpoints, independent of bus timing."""
import random
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, Testbench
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


# 1. Initialize the external serial peer and the hardware CSR configuration.
async def prepare(tb: Testbench, flags):
    # The generic TB initializes pins to zero. Set serial idle before resetting
    # the receiver, so initialization cannot become an unintended start bit.
    await tb.drive(CLK, rx_i=1, gnt_i=0, valid_i=0, rdata_i=0, err_i=0)
    await tb.reset(cycles=8)
    await tb.wait_cycles(CLK, 8)
    await tb.write("CTRL", NCO << 16 | flags)
    await tb.write("FIFO_CTRL", 3)
    await tb.wait_cycles(CLK, BIT_CYCLES)
    await tb.check("CTRL", NCO << 16 | flags)


# 2. Independent serial stimulus and bit-cell observations.
async def send_frame(tb: Testbench, byte, *, bit_cycles=BIT_CYCLES, **framing):
    for bit in uart_frame(byte, **framing):
        await tb.drive(CLK, rx_i=bit)
        await tb.wait_cycles(CLK, bit_cycles)
    await tb.drive(CLK, rx_i=1)
    await tb.wait_cycles(CLK, bit_cycles)


async def receive_frame(tb: Testbench, byte, *, bit_cycles=BIT_CYCLES, **framing):
    # Detect the real start edge, then sample the middle of every serial cell.
    await tb.wait_event(CLK, "tx_o", 0, timeout_cycles=max(1024, 2 * bit_cycles))
    await tb.wait_cycles(CLK, bit_cycles // 2 - 1)
    for index, bit in enumerate(uart_frame(byte, **framing)):
        if index:
            await tb.wait_cycles(CLK, bit_cycles - 1)
        await tb.check_signals(CLK, tx_o=bit)


# 3. Verify received FIFO data and occupancy.
async def check_rx(tb: Testbench, values):
    await tb.wait_cycles(CLK, 2 * BIT_CYCLES)
    await tb.check("FIFO_STATUS", len(values) << 16, mask=0xff0000)
    for byte in values:
        await tb.check("RDATA", byte, mask=0xff)
    await tb.check("FIFO_STATUS", 0, mask=0xff0000)


# 4. Exercise direct line loopback and reset behavior.
async def line_loopback(tb: Testbench):
    await prepare(tb, 0x23)
    for bit in (1, 0, 1, 0, 1):
        await tb.drive(CLK, rx_i=bit)
        await tb.check_signals(CLK, tx_o=bit)
        await tb.wait_cycles(CLK, 6)
    await tb.reset(cycles=8)
    await tb.wait_cycles(CLK, 8)
    await tb.check("FIFO_STATUS", 0)
    await tb.check("STATUS", 0x3c, mask=0x3f)
    await tb.check_signals(CLK, req_o=0, addr_o=0, we_o=0, wdata_o=0, be_o=0, cio_tx_en_o=1)


# 5. External host request and independent fabric response.
async def host_command(tb: Testbench, command, *, bit_cycles=BIT_CYCLES,
                       response=HostResponse(0x12345678, True)):
    for byte in command.encode():
        await send_frame(tb, byte, bit_cycles=bit_cycles)
    await tb.wait_event(CLK, "req_o", 1, timeout_cycles=256)
    for _ in range(4):
        await tb.check_signals(CLK, req_o=1, **command.bus_outputs())
    await tb.drive(CLK, gnt_i=1)
    await tb.wait_cycles(CLK, 1)
    await tb.drive(CLK, gnt_i=0)
    await tb.check_signals(CLK, req_o=0)
    # Return a separate fabric response, never a same-cycle grant/response.
    await tb.wait_cycles(CLK, 4)
    async def reply():
        await tb.drive(CLK, valid_i=1, rdata_i=response.data, err_i=int(response.error))
        await tb.wait_cycles(CLK, 1)
        await tb.drive(CLK, valid_i=0)
    if command.write:
        await reply()
        for _ in range(12 * bit_cycles):
            await tb.check_signals(CLK, req_o=0, tx_o=1)
    else:
        async def receive():
            for byte in response.encode():
                await receive_frame(tb, byte, bit_cycles=bit_cycles)
        await tb.parallel(reply(), receive())
        await tb.check_signals(CLK, req_o=0, tx_o=1)


# 6. Named functional cases using the peer and the actual DUT.
def make(name, seed):
    host = name.startswith("host_")

    async def sequence(tb: Testbench) -> None:
        if name in ("smoke", "line_loopback"):
            await line_loopback(tb)
        elif name == "tx_serial":
            await prepare(tb, 0xc3)
            async def send():
                await tb.write("WDATA", 0xa5)
            await tb.parallel(send(), receive_frame(tb, 0xa5, parity=True, odd=True))
            await tb.poll("STATUS", 0xc, mask=0xc)
        elif name in ("corners", "rx_fifo", "random_seed_1", "random_seed_2", "noise_filter"):
            filtered = name.startswith("random") or name == "noise_filter"
            await prepare(tb, 7 if filtered else 3)
            if name.startswith("random"):
                rng = random.Random("uart:random:rx" if name[-1] == "1" else "uart:random:rx:2")
                values = [rng.getrandbits(8) for _ in range(4)]
            elif name == "noise_filter":
                await tb.drive(CLK, rx_i=0)
                await tb.wait_cycles(CLK, 1)
                await tb.drive(CLK, rx_i=1)
                await tb.wait_cycles(CLK, 64)
                values = [0xa6]
            else:
                values = [0x00, 0xff, 0x55, 0xaa]
            for byte in values:
                await send_frame(tb, byte)
            await check_rx(tb, values)
        elif name in ("reconfig", "parity_reconfig"):
            await prepare(tb, 0x13)
            await tb.write("WDATA", 0x5a)
            await tb.poll("FIFO_STATUS", 1 << 16, mask=0xff0000, timeout_cycles=512)
            await check_rx(tb, [0x5a])
            await tb.write("CTRL", NCO << 16 | 0xd3)
            await tb.check("CTRL", NCO << 16 | 0xd3)
            await tb.write("WDATA", 0xc3)
            await tb.poll("FIFO_STATUS", 1 << 16, mask=0xff0000, timeout_cycles=512)
            await check_rx(tb, [0xc3])
            await tb.check_signals(CLK, tx_o=1)
        elif name in ("parity_error", "framing_error"):
            await prepare(tb, 0xc3 if name == "parity_error" else 3)
            if name == "parity_error":
                await send_frame(tb, 0x5a, parity=True, odd=True, bad_parity=True)
                await check_rx(tb, [])
                await send_frame(tb, 0xc3, parity=True, odd=True)
            else:
                for bit in (*uart_frame(0x55)[:-1], 0):
                    await tb.drive(CLK, rx_i=bit)
                    await tb.wait_cycles(CLK, BIT_CYCLES)
                await tb.drive(CLK, rx_i=1)
                await tb.wait_cycles(CLK, 2 * BIT_CYCLES)
                await check_rx(tb, [])
                await send_frame(tb, 0xc3)
            await check_rx(tb, [0xc3])
        elif name == "fifo_reset":
            # Keep TX disabled while proving independently triggered FIFO clears.
            await prepare(tb, 2)
            await send_frame(tb, 0x6d)
            await tb.write("WDATA", 0x12)
            await tb.write("WDATA", 0x34)
            # WDATA.qe is registered; the FIFO consumes it on the next edge.
            await tb.wait_cycles(CLK, 1)
            await tb.check("FIFO_STATUS", 0x10002)
            await tb.write("FIFO_CTRL", 1)
            # FIFO_CTRL.qe is registered too; observe after the clear edge.
            await tb.wait_cycles(CLK, 1)
            await tb.check("FIFO_STATUS", 2)
            await tb.write("FIFO_CTRL", 2)
            await tb.wait_cycles(CLK, 1)
            await tb.check("FIFO_STATUS", 0)
        elif name == "auto_toggle":
            await prepare(tb, 3)
            for value in (0x55550004, 0xaaaa00c0, 0x80000003):
                await tb.write("CTRL", value)
                await tb.check("CTRL", value)
        elif name == "host_ownership":
            await prepare(tb, 3)
            await tb.write("WDATA", 0x55)
            await tb.wait_cycles(CLK, 32)
            await tb.check_signals(CLK, tx_o=1, req_o=0)
            await tb.check("FIFO_STATUS", 0)
            # First command byte remains pending or is consumed only by the bridge.
            # A non-SOF byte remains in the legacy parser's idle RX FIFO.
            await send_frame(tb, 0x3c)
            await tb.check("FIFO_STATUS", 1 << 16)
            await tb.check("RDATA", 0)
            await tb.check("FIFO_STATUS", 1 << 16)
            await tb.write("FIFO_CTRL", 1)
            # FIFO_CTRL.qe is registered too; observe after the clear edge.
            await tb.wait_cycles(CLK, 1)
            await tb.check("FIFO_STATUS", 0)
            for byte in HostRequest(0x10000040).encode():
                await send_frame(tb, byte)
            await tb.wait_event(CLK, "req_o", 1)
            await tb.check_signals(CLK, req_o=1, addr_o=0x10000040)
            await tb.reset(cycles=8)
            await tb.wait_cycles(CLK, 8)
            await tb.check_signals(CLK, req_o=0, we_o=0, addr_o=0, cio_tx_en_o=1)
        elif name == "host_boot":
            # No device CSR transaction: the serial peer is the only master.
            await tb.drive(CLK, rx_i=1, gnt_i=0, valid_i=0, rdata_i=0, err_i=0)
            await tb.reset(cycles=8)
            await tb.wait_cycles(CLK, 8)
            await tb.check_signals(CLK, tx_o=1, req_o=0)
            address, data = 0x10000080, 0x76543210
            response = HostResponse(data, False)
            await host_command(tb, HostRequest(address, write=True, data=data),
                               bit_cycles=BOOT_BIT_CYCLES, response=response)
            await host_command(tb, HostRequest(address),
                               bit_cycles=BOOT_BIT_CYCLES, response=response)
        elif host:
            await prepare(tb, 3)
            await host_command(tb, REQUESTS[name])
        else:
            raise ValueError(name)

    return Scenario(name, sequence, rtl_parameters={"EnableHost": int(host)},
                    seed=seed, timeout_us=5000 if name == "host_boot" else 1000)
