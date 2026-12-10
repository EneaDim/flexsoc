"""Reject live switching; switch cleanly only after coordinated reset."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation
from ..common import ADC, FixedTiming, TimingConfig, configuration, program, check_snapshot, encode


def build(seed=1):
    """Verify two independent epochs and ignore unselected ADC data in loopback."""
    cfg = TimingConfig()
    model = FixedTiming(cfg)
    samples = tuple((k*1000-5000,4000-k*800) for k in range(12))
    records = tuple(encode(x) for x in samples)
    noise = tuple(encode((-i,-q)) for i,q in samples)
    expected = tuple(encode(y) for pair in samples for y in model.compute(pair))

    async def sequence(ctx):
        """Finish the ADC epoch before reset; exercise both inputs in loopback."""
        await ctx.send('adc_in', records)
        await ctx.wait_checked('symbols_out')
        await check_snapshot(ctx, model, len(records), False)
        await ctx.write(ADC.name, 'CTRL', ADC.CTRL(EN=1, LOOPBACK=1))
        await ctx.write(ADC.name, 'COMMAND', ADC.COMMAND(COMMIT=1))
        await ctx.poll(ADC.name, 'STATUS', 5, mask=7)
        await ctx.reset()
        await program(ctx, cfg, True)
        ticket = ctx.expect('symbols_out', expected)
        await ctx.parallel(ctx.send('tx_loopback_in', records), ctx.send('adc_in', noise))
        await ctx.wait_checked(ticket)
        await check_snapshot(ctx, model, len(records), True)
        await ctx.check(ADC.name, 'ADC_SAMPLE_COUNT', 0)

    return Scenario('source_switch', sequence, seed=seed, csr_config=configuration(cfg, False),
                    inputs={'adc_in': records+noise, 'tx_loopback_in': records},
                    expected={'symbols_out': (StreamExpectation(expected),)})
