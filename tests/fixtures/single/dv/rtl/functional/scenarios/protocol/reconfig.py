"""Commit a new independent filter epoch after the old output is checked."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation
from ..equalizer import EqualizerConfig, FixedAdaptiveEqualizer, configuration, program, check_snapshot


def build(seed=1):
    """Prove both a real reconfiguration and a cleared delay line."""
    first, second = FixedAdaptiveEqualizer(), FixedAdaptiveEqualizer(EqualizerConfig(adapt=False), (32768,-16384,0,0,0,0,0,0))
    x1, x2 = (20000,-15000,10000), (16000,0,-16000,0)
    y1 = tuple({'result': first.compute(x)&0xffff} for x in x1)
    y2 = tuple({'result': second.compute(x)&0xffff} for x in x2)
    a = tuple({'sample': x&0xffff} for x in x1)
    b = tuple({'sample': x&0xffff} for x in x2)

    async def sequence(ctx):
        """Commit only after the previous results and snapshot have passed."""
        await ctx.send('samples_in', a)
        await ctx.wait_checked('samples_out')
        await check_snapshot(ctx, first, y1[-1]['result'])
        await program(ctx, second.config, second.initial_taps)
        ticket = ctx.expect('samples_out', y2)
        await ctx.send('samples_in', b)
        await ctx.wait_checked(ticket)
        await check_snapshot(ctx, second, y2[-1]['result'])

    return Scenario('reconfig', sequence, seed=seed, csr_config=configuration(first.config, first.initial_taps),
                    inputs={'samples_in': a+b}, expected={'samples_out': (StreamExpectation(y1),)})
