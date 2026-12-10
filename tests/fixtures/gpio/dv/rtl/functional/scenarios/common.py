"""GPIO checks based on independent pin values, not generated RTL internals."""
from gpio_model import InterruptConfig, interrupt_value
from flexsoc.tasks.dv.rtl.functional.tests import Scenario
import random

CLK = "clk_i"

async def direct(ctx, inputs, outputs, enables):
    await ctx.drive(CLK, cio_gpio_i=inputs)
    await ctx.write("", "DIRECT", outputs | (enables << 4))
    await ctx.wait_cycles(CLK, 6)
    await ctx.check_signals(CLK, cio_gpio_o=outputs, cio_gpio_en_o=enables)
    await ctx.check("", "DIRECT", outputs | (enables << 4))
    await ctx.check("", "DATA_IN", inputs)


def make(name, seed):
    async def sequence(ctx):
        if name == "smoke":
            await ctx.check_signals(CLK, cio_gpio_o=0, cio_gpio_en_o=0, intr_gpio_o=0)
            await direct(ctx, 0, 5, 15)
        elif name == "corners":
            await direct(ctx, 0, 0, 0)
            await direct(ctx, 15, 15, 15)
        elif name == "reconfig":
            await direct(ctx, 3, 3, 3)
            await direct(ctx, 3, 12, 10)
        elif name.startswith("random_seed_"):
            rng = random.Random(f"gpio:random:{name[-1]}")
            await direct(ctx, *(rng.randrange(16) for _ in range(3)))
        elif name == "auto_toggle":
            for i in range(4):
                await direct(ctx, 1 << i, 1 << i, 15 ^ (1 << i))
        elif name == "interrupt_levels":
            previous, current, high, low = 0, 0x5, 0x5, 0xa
            await ctx.drive(CLK, cio_gpio_i=current)
            await ctx.write("", "INTR_CTRL", high << 8 | low << 12)
            await ctx.wait_cycles(CLK, 6)
            await ctx.check("", "DATA_IN", current)
            await ctx.check_signals(CLK, intr_gpio_o=interrupt_value(previous, current,
                InterruptConfig(high=high, low=low)))
        elif name == "interrupt_edges":
            await ctx.drive(CLK, cio_gpio_i=0)
            await ctx.write("", "INTR_CTRL", 0x11)
            await ctx.wait_cycles(CLK, 6)
            for value in (1, 0):
                await ctx.drive(CLK, cio_gpio_i=value)
                await ctx.wait_event(CLK, "intr_gpio_o", 1, timeout_cycles=12)
                await ctx.wait_cycles(CLK, 6)
                await ctx.check_signals(CLK, intr_gpio_o=0)
        elif name == "input_filter":
            pin = 1
            await ctx.drive(CLK, cio_gpio_i=0)
            await ctx.write("", "INTR_CTRL", pin << 16)
            await ctx.wait_cycles(CLK, 20)
            await ctx.drive(CLK, cio_gpio_i=pin)
            await ctx.wait_cycles(CLK, 7)
            await ctx.drive(CLK, cio_gpio_i=0)
            await ctx.wait_cycles(CLK, 20)
            await ctx.check("", "DATA_IN", 0)
            await ctx.drive(CLK, cio_gpio_i=pin)
            await ctx.wait_cycles(CLK, 25)
            await ctx.check("", "DATA_IN", pin)
        else:
            raise ValueError(name)
    return Scenario(name, sequence, seed=seed)
