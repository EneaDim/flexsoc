"""GPIO checks based on independent pin values, not generated RTL internals."""
from gpio_model import InterruptConfig, interrupt_value
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, Testbench
import random

CLK = "clk_i"

# 1. Shared pin-level stimulus and register checks.
async def direct(tb: Testbench, inputs, outputs, enables):
    await tb.drive(CLK, cio_gpio_i=inputs)
    await tb.write("DIRECT", outputs | (enables << 4))
    await tb.wait_cycles(CLK, 6)
    await tb.check_signals(CLK, cio_gpio_o=outputs, cio_gpio_en_o=enables)
    await tb.check("DIRECT", outputs | (enables << 4))
    await tb.check("DATA_IN", inputs)


# 2. Named authored cases: select a functional sequence, not a bus protocol.
def make(name, seed):
    async def sequence(tb: Testbench) -> None:
        if name == "smoke":
            await tb.check_signals(CLK, cio_gpio_o=0, cio_gpio_en_o=0, intr_gpio_o=0)
            await direct(tb, 0, 5, 15)
        elif name == "corners":
            await direct(tb, 0, 0, 0)
            await direct(tb, 15, 15, 15)
        elif name == "reconfig":
            await direct(tb, 3, 3, 3)
            await direct(tb, 3, 12, 10)
        elif name.startswith("random_seed_"):
            rng = random.Random(f"gpio:random:{name[-1]}")
            await direct(tb, *(rng.randrange(16) for _ in range(3)))
        elif name == "auto_toggle":
            for i in range(4):
                await direct(tb, 1 << i, 1 << i, 15 ^ (1 << i))
        elif name == "interrupt_levels":
            previous, current, high, low = 0, 0x5, 0x5, 0xa
            await tb.drive(CLK, cio_gpio_i=current)
            await tb.write("INTR_CTRL", high << 8 | low << 12)
            await tb.wait_cycles(CLK, 6)
            await tb.check("DATA_IN", current)
            await tb.check_signals(CLK, intr_gpio_o=interrupt_value(previous, current,
                InterruptConfig(high=high, low=low)))
        elif name == "interrupt_edges":
            await tb.drive(CLK, cio_gpio_i=0)
            await tb.write("INTR_CTRL", 0x11)
            await tb.wait_cycles(CLK, 6)
            for value in (1, 0):
                await tb.drive(CLK, cio_gpio_i=value)
                await tb.wait_event(CLK, "intr_gpio_o", 1, timeout_cycles=12)
                await tb.wait_cycles(CLK, 6)
                await tb.check_signals(CLK, intr_gpio_o=0)
        elif name == "input_filter":
            pin = 1
            await tb.drive(CLK, cio_gpio_i=0)
            await tb.write("INTR_CTRL", pin << 16)
            await tb.wait_cycles(CLK, 20)
            await tb.drive(CLK, cio_gpio_i=pin)
            await tb.wait_cycles(CLK, 7)
            await tb.drive(CLK, cio_gpio_i=0)
            await tb.wait_cycles(CLK, 20)
            await tb.check("DATA_IN", 0)
            await tb.drive(CLK, cio_gpio_i=pin)
            await tb.wait_cycles(CLK, 25)
            await tb.check("DATA_IN", pin)
        else:
            raise ValueError(name)
    return Scenario(name, sequence, seed=seed)
