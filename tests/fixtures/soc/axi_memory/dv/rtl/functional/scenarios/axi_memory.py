"""Drive real AXI pins with the pinned Cocotb AXI BFM; check the RTL memory."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, Testbench

RAM = 0x80000000
PERIPHERAL = 0x10000000


# Live DUT sequence: bind the actual hardware and execute the authored checks.
async def sequence(tb: Testbench) -> None:
    """Exercise both masters, native memory, peripheral bridge and response errors."""
    import cocotb
    from cocotb.triggers import FallingEdge, ReadOnly
    from cocotbext.axi import AxiBus, AxiMaster, AxiLiteBus, AxiLiteRam

    dut = tb.dut
    # The pinned AXI BFM has no ATOP field; own only these two extension pins.
    await tb.drive("clk_i", cpu_awatop=0, dma_awatop=0)
    cpu = AxiMaster(AxiBus.from_prefix(dut, "cpu"), dut.clk_i, dut.rst_ni, reset_active_level=False)
    dma = AxiMaster(AxiBus.from_prefix(dut, "dma"), dut.clk_i, dut.rst_ni, reset_active_level=False)
    # Only the external Lite endpoint is a BFM. The RAM behind the full fabric is synthesizable RTL.
    peripheral = AxiLiteRam(AxiLiteBus.from_prefix(dut, "peripheral"), dut.clk_i,
                            dut.rst_ni, reset_active_level=False, size=4096)
    word_bytes = len(dut.cpu_wdata) // 8
    score = tb.scoreboard
    pending = {name: 0 for name in ("cpu", "dma")}
    maximum = {name: 0 for name in pending}
    stalls = {f"{name}_{channel}": 0 for name in pending for channel in ("b", "r")}
    previous = {}

    def value(name):
        """Read a real simulator handle, never an expected-data model."""
        return int(getattr(dut, name).value)

    async def monitor():
        """Observe settled pre-edge handshakes and response stability for both masters."""
        while True:
            await FallingEdge(dut.clk_i)
            await ReadOnly()
            if not value("rst_ni"):
                previous.clear()
                for name in pending:
                    pending[name] = 0
                continue
            for name in pending:
                for channel in ("aw", "w", "ar", "b", "r"):
                    prefix = f"{name}_{channel}"
                    valid, ready = value(prefix + "valid"), value(prefix + "ready")
                    if channel in ("b", "r"):
                        fields = ("id", "resp", "user") if channel == "b" else ("id", "resp", "user", "data", "last")
                        payload = tuple(value(prefix + field) for field in fields)
                        if prefix in previous:
                            score.compare(prefix + " valid while stalled", valid, 1)
                            for field, observed, expected in zip(fields, payload, previous[prefix]):
                                score.compare(prefix + field + " stable", observed, expected)
                        if valid and not ready:
                            stalls[prefix] += 1
                            previous[prefix] = payload
                        else:
                            previous.pop(prefix, None)
                    if valid and ready:
                        if channel in ("aw", "w", "ar"):
                            tb.applied += 1
                        if channel == "ar":
                            pending[name] += 1
                            maximum[name] = max(maximum[name], pending[name])
                        if channel == "b" or (channel == "r" and value(prefix + "last")):
                            tb.transactions += 1
                            if channel == "r":
                                pending[name] -= 1
                        if channel in ("aw", "ar", "b") or (channel == "r" and value(prefix + "last")):
                            tb.artifacts.event("axi_handshake", master=name, channel=channel,
                                                   id=value(prefix + "id"))

    async def write(master, address, payload, *, response=0, **options):
        """Check the actual B response after Cocotb completes a native write."""
        result = await master.write(address, payload, **options)
        score.compare(f"B response {address:#x}", int(result.resp), response)

    async def read(master, address, length, *, expected=None, response=0, **options):
        """Check R response and the returned bytes, including cache-line bursts."""
        result = await master.read(address, length, **options)
        score.compare(f"R response {address:#x}", int(result.resp), response)
        score.compare(f"R length {address:#x}", len(result.data), length)
        if expected is not None:
            score.compare(f"R data {address:#x}", int.from_bytes(result.data, "little"),
                          int.from_bytes(expected, "little"))

    worker = cocotb.start_soon(monitor())
    line = bytes(range(64))
    other = bytes(reversed(range(64)))
    try:
        await tb.parallel(write(cpu, RAM, line, awid=1), write(dma, RAM + 64, other, awid=1))
        await tb.parallel(read(cpu, RAM + 64, 64, expected=other, arid=2),
                           read(dma, RAM, 64, expected=line, arid=2))
        # Narrow, unaligned byte lanes must not overwrite neighbouring bytes.
        await write(cpu, RAM + 3, b"\xa5\x5a", awid=3)
        patched = line[:3] + b"\xa5\x5a" + line[5:]
        await read(dma, RAM, 64, expected=patched, arid=3)
        # Native Full-to-Lite bridge must split an INCR burst and reflect IDs.
        await write(cpu, PERIPHERAL, line[:2 * word_bytes], awid=4, cache=3)
        await read(cpu, PERIPHERAL, 2 * word_bytes, expected=line[:2 * word_bytes], arid=4, cache=3)
        # Two distinct destinations can accept independent outstanding read IDs.
        cpu.read_if.r_channel.pause = True
        pending_reads = [cocotb.start_soon(read(cpu, RAM, 64, expected=patched, arid=5)),
                         cocotb.start_soon(read(cpu, PERIPHERAL, word_bytes,
                                                 expected=line[:word_bytes], arid=6))]
        await tb.wait_cycles("clk_i", 40)
        cpu.read_if.r_channel.pause = False
        for task in pending_reads:
            await task
        # Observe B backpressure with the real memory responder.
        cpu.write_if.b_channel.pause = True
        pending_write = cocotb.start_soon(write(cpu, RAM + 128, other, awid=7))
        await tb.wait_cycles("clk_i", 40)
        cpu.write_if.b_channel.pause = False
        await pending_write
        await read(dma, RAM + 128, 64, expected=other, arid=7)
        # Unmapped or inaccessible addresses must not alias the memory.
        await read(cpu, RAM + 0x10000, word_bytes, response=3, arid=8)
        await write(cpu, RAM + 0x10000, b"\xff" * word_bytes, response=3, awid=8)
        await read(dma, PERIPHERAL, word_bytes, response=3, arid=8)
        if len(dut.cpu_araddr) == 64:
            await read(cpu, RAM + (1 << 32), word_bytes, response=3, arid=9)
        # The memory profile explicitly rejects exclusive and non-INCR requests.
        await write(cpu, RAM, b"\xff" * word_bytes, response=2, awid=9, lock=1)
        await read(cpu, RAM, word_bytes, response=2, arid=9, lock=1)
        await read(cpu, RAM, 4 * word_bytes, response=2, arid=10, burst=2)
        # AXI4+ATOP extension: store-only atomic add must be rejected without a write.
        await tb.drive("clk_i", cpu_awatop=0x10)
        await write(cpu, RAM, b"\xff" * word_bytes, response=2, awid=11)
        await tb.drive("clk_i", cpu_awatop=0)
        await read(cpu, RAM, 64, expected=patched, arid=11)
        await tb.wait_cycles("clk_i", 4)
        for name in pending:
            score.compare(name + " pending reads", pending[name], 0)
        tb.check_measurement("CPU outstanding read IDs", maximum["cpu"], minimum=2, maximum=4)
        for channel in ("cpu_b", "cpu_r"):
            tb.check_measurement(channel + " stalled cycles", stalls[channel], minimum=1, maximum=1000)
        # Reset protocol state at a quiescent boundary; the on-chip RAM is retained.
        await tb.reset(cycles=8)
        await read(cpu, RAM, 64, expected=patched, arid=1)
        await read(dma, RAM + 64, 64, expected=other, arid=2)
        await tb.wait_cycles("clk_i", 4)
        if worker.done():
            await worker
    finally:
        worker.cancel()
        # Keep the BFM referenced through the complete scenario.
        _ = peripheral


# Scenario contract: construct the plan without starting a simulator.
def build(seed=1):
    """Return the bounded processorless native RTL scenario."""
    return Scenario("axi_memory", sequence, timeout_us=2000, seed=seed)
