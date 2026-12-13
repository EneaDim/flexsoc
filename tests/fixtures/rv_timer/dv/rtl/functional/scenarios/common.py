"""Timer verification through public CSRs and the interrupt pin."""
import random
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, Testbench

CLK = "clk_i"
IRQ = "intr_timer_expired_hart0_timer0_o"

# 1. Program and check a stopped timer before exercising active behavior.
async def stopped(tb: Testbench, prescale, step, count, compare):
    await tb.write("CTRL", 0)
    for register, value in (("CFG0", prescale | step << 16), ("TIMER_V0", count),
                            ("COMPARE_V0", compare)):
        await tb.write(register, value)
        await tb.check(register, value)
    await tb.check_signals(CLK, **{IRQ: 0})


# 2. Named timer cases: register access, counting, capture and interrupt checks.
def make(name, seed):
    async def sequence(tb: Testbench) -> None:
        await tb.drive(CLK, gpio_intr_i=0)
        if name == "smoke":
            for register, value in (("CTRL",0),("CFG0",1<<16),("TIMER_V0",0),
                                    ("COMPARE_V0",0xffffffff),("INTR_ENABLE0",0),("INTR_STATE0",0)):
                await tb.check(register, value)
            await tb.check_signals(CLK, **{IRQ: 0})
        elif name == "corners":
            await stopped(tb, 0xfff, 0xff, 0xffffffff, 0)
        elif name == "reconfig":
            for values in ((7, 1, 0x10, 0x100), (3, 5, 0x12345678, 0x87654321)):
                await stopped(tb, *values)
        elif name.startswith("random_seed_"):
            rng = random.Random(int(name[-1]))
            await stopped(tb, rng.randrange(4096), rng.randrange(256), rng.getrandbits(32), rng.getrandbits(32))
        elif name == "auto_toggle":
            for value in (0x55555555, 0xaaaaaaaa, 0):
                await stopped(tb, value & 0xfff, value & 0xff, value, value)
        elif name == "timer":
            await stopped(tb, 0, 1, 0, 0)
            await tb.write("INTR_ENABLE0", 1)
            await tb.write("CTRL", 1)
            await tb.wait_event(CLK, IRQ, 1)
            await tb.check("INTR_STATE0", 1)
            await tb.write("COMPARE_V0", 0xffffffff)
            await tb.wait_cycles(CLK, 8)
            await tb.check("INTR_STATE0", 0)
            await tb.check_signals(CLK, **{IRQ: 0})
            await tb.write("CTRL", 0)
        elif name == "interrupt_test":
            await tb.write("INTR_ENABLE0", 1)
            await tb.write("INTR_TEST0", 1)
            await tb.check("INTR_STATE0", 1)
            await tb.check_signals(CLK, **{IRQ: 1})
            await tb.write("INTR_ENABLE0", 0)
            await tb.check_signals(CLK, **{IRQ: 0})
            await tb.check("INTR_STATE0", 1)
            await tb.write("INTR_STATE0", 1)
            await tb.check("INTR_STATE0", 0)
        elif name == "counting":
            await stopped(tb, 3, 5, 0xfffffffe, 0xffffffff)
            # GPIO pulses delimit an exact 41-cycle active window, independent of CSR latency.
            await tb.write("CTRL", 2)
            await tb.drive(CLK, gpio_intr_i=1)
            await tb.drive(CLK, gpio_intr_i=0)
            await tb.wait_cycles(CLK, 40)
            await tb.drive(CLK, gpio_intr_i=1)
            await tb.drive(CLK, gpio_intr_i=0)
            await tb.check("TIMER_V0", 48)
            await tb.wait_cycles(CLK, 12)
            await tb.check("TIMER_V0", 48)
        elif name == "capture":
            await stopped(tb, 0, 1, 0, 0xffffffff)
            await tb.write("CTRL", 2)
            await tb.drive(CLK, gpio_intr_i=1)
            await tb.drive(CLK, gpio_intr_i=0)
            await tb.wait_cycles(CLK, 16)
            await tb.drive(CLK, gpio_intr_i=1)
            await tb.drive(CLK, gpio_intr_i=0)
            await tb.check("TIMER_V0", 17)
            await tb.wait_cycles(CLK, 16)
            await tb.check("TIMER_V0", 17)
        else:
            raise ValueError(name)
    return Scenario(name, sequence, seed=seed)
