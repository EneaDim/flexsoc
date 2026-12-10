"""Timer verification through public CSRs and the interrupt pin."""
import random
from flexsoc.tasks.dv.rtl.functional.tests import Scenario

CLK = "clk_i"
IRQ = "intr_timer_expired_hart0_timer0_o"

async def stopped(ctx, prescale, step, count, compare):
    await ctx.write("", "CTRL", 0)
    for register, value in (("CFG0", prescale | step << 16), ("TIMER_V0", count),
                            ("COMPARE_V0", compare)):
        await ctx.write("", register, value)
        await ctx.check("", register, value)
    await ctx.check_signals(CLK, **{IRQ: 0})


def make(name, seed):
    async def sequence(ctx):
        await ctx.drive(CLK, gpio_intr_i=0)
        if name == "smoke":
            for register, value in (("CTRL",0),("CFG0",1<<16),("TIMER_V0",0),
                                    ("COMPARE_V0",0xffffffff),("INTR_ENABLE0",0),("INTR_STATE0",0)):
                await ctx.check("", register, value)
            await ctx.check_signals(CLK, **{IRQ: 0})
        elif name == "corners":
            await stopped(ctx, 0xfff, 0xff, 0xffffffff, 0)
        elif name == "reconfig":
            for values in ((7, 1, 0x10, 0x100), (3, 5, 0x12345678, 0x87654321)):
                await stopped(ctx, *values)
        elif name.startswith("random_seed_"):
            rng = random.Random(int(name[-1]))
            await stopped(ctx, rng.randrange(4096), rng.randrange(256), rng.getrandbits(32), rng.getrandbits(32))
        elif name == "auto_toggle":
            for value in (0x55555555, 0xaaaaaaaa, 0):
                await stopped(ctx, value & 0xfff, value & 0xff, value, value)
        elif name == "timer":
            await stopped(ctx, 0, 1, 0, 0)
            await ctx.write("", "INTR_ENABLE0", 1)
            await ctx.write("", "CTRL", 1)
            await ctx.wait_event(CLK, IRQ, 1)
            await ctx.check("", "INTR_STATE0", 1)
            await ctx.write("", "COMPARE_V0", 0xffffffff)
            await ctx.wait_cycles(CLK, 8)
            await ctx.check("", "INTR_STATE0", 0)
            await ctx.check_signals(CLK, **{IRQ: 0})
            await ctx.write("", "CTRL", 0)
        elif name == "interrupt_test":
            await ctx.write("", "INTR_ENABLE0", 1)
            await ctx.write("", "INTR_TEST0", 1)
            await ctx.check("", "INTR_STATE0", 1)
            await ctx.check_signals(CLK, **{IRQ: 1})
            await ctx.write("", "INTR_ENABLE0", 0)
            await ctx.check_signals(CLK, **{IRQ: 0})
            await ctx.check("", "INTR_STATE0", 1)
            await ctx.write("", "INTR_STATE0", 1)
            await ctx.check("", "INTR_STATE0", 0)
        elif name == "counting":
            await stopped(ctx, 3, 5, 0xfffffffe, 0xffffffff)
            # GPIO pulses delimit an exact 41-cycle active window, independent of CSR latency.
            await ctx.write("", "CTRL", 2)
            await ctx.drive(CLK, gpio_intr_i=1)
            await ctx.drive(CLK, gpio_intr_i=0)
            await ctx.wait_cycles(CLK, 40)
            await ctx.drive(CLK, gpio_intr_i=1)
            await ctx.drive(CLK, gpio_intr_i=0)
            await ctx.check("", "TIMER_V0", 48)
            await ctx.wait_cycles(CLK, 12)
            await ctx.check("", "TIMER_V0", 48)
        elif name == "capture":
            await stopped(ctx, 0, 1, 0, 0xffffffff)
            await ctx.write("", "CTRL", 2)
            await ctx.drive(CLK, gpio_intr_i=1)
            await ctx.drive(CLK, gpio_intr_i=0)
            await ctx.wait_cycles(CLK, 16)
            await ctx.drive(CLK, gpio_intr_i=1)
            await ctx.drive(CLK, gpio_intr_i=0)
            await ctx.check("", "TIMER_V0", 17)
            await ctx.wait_cycles(CLK, 16)
            await ctx.check("", "TIMER_V0", 17)
        else:
            raise ValueError(name)
    return Scenario(name, sequence, seed=seed)
