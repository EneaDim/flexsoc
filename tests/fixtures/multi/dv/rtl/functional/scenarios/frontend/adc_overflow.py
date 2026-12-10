"""Prove loss accounting with a real valid-only ADC and a stopped DSP."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario
from ..common import ADC, DSP, FixedTiming, TimingConfig, configuration, program, check_snapshot, encode


def build(seed=1):
    """Fill a four-word FIFO plus one pending gearbox word, then force loss."""
    cfg = TimingConfig()
    vectors = tuple(encode((k, -k)) for k in range(32))
    recovery_samples = tuple((k*1000,-k*900) for k in range(12))
    recovery = tuple(encode(x) for x in recovery_samples)
    model = FixedTiming(cfg)
    expected = tuple(encode(y) for pair in recovery_samples for y in model.compute(pair))

    async def sequence(ctx):
        """Check actual losses, then restart all FIFO endpoints and timing state."""
        await ctx.send('adc_in', vectors)
        await ctx.poll(ADC.name, 'ADC_SAMPLE_COUNT', 32)
        await ctx.check(ADC.name, 'DROPPED_SAMPLES', 22)
        await ctx.check(ADC.name, 'STATUS', 3)
        await ctx.poll(DSP.name, 'STATUS', 2, mask=7)
        # A DSP commit after the discontinuity must be rejected.
        await ctx.write(DSP.name, 'COMMAND', DSP.COMMAND(COMMIT=1))
        await ctx.poll(DSP.name, 'STATUS', 6, mask=7)
        await ctx.reset()
        await program(ctx, cfg, False)
        ticket = ctx.expect('symbols_out', expected)
        await ctx.send('adc_in', recovery)
        await ctx.wait_checked(ticket)
        await check_snapshot(ctx, model, len(recovery), False)

    return Scenario('adc_overflow', sequence, seed=seed,
                    rtl_parameters={'AdcFifoDepth': 4, 'GearboxFactor': 2},
                    csr_config=configuration(cfg, False, start_dsp=False),
                    inputs={'adc_in': vectors+recovery}, expected={'symbols_out': ()})
