"""Reset the accepted-sample state between two identical independent epochs."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation
from ..equalizer import FixedAdaptiveEqualizer, configuration, program, check_snapshot


def build(seed=1):
    """A reset restores the default filter and requires a fresh commit."""
    m = FixedAdaptiveEqualizer()
    x = (16000,-16000,14000,0)
    vectors = tuple({'sample': v&0xffff} for v in x)
    expected = tuple({'result': m.compute(v)&0xffff} for v in x)

    async def sequence(ctx):
        """Complete first epoch, reset, then prove the same results and state."""
        await ctx.send('samples_in', vectors)
        await ctx.wait_checked('samples_out')
        await check_snapshot(ctx, m, expected[-1]['result'])
        await ctx.reset()
        await program(ctx, m.config, m.initial_taps)
        ticket = ctx.expect('samples_out', expected)
        await ctx.send('samples_in', vectors)
        await ctx.wait_checked(ticket)
        await check_snapshot(ctx, m, expected[-1]['result'])

    return Scenario('reset', sequence, seed=seed, csr_config=configuration(m.config,m.initial_taps),
                    inputs={'samples_in': vectors+vectors}, expected={'samples_out': (StreamExpectation(expected),)})
