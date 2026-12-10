"""Exercise the DSP shadow-control rejection and recovery contract."""
from dataclasses import asdict

from flexsoc.tasks.dv.rtl.functional.tests import Scenario
from ..common import ADC, DSP, FixedTiming, TimingConfig, configuration, program, check_snapshot, encode


def build(seed=1):
    """Check every invalid bound, simultaneous command, then a valid one-time commit."""
    cfg = TimingConfig()
    samples = tuple((k*400-1200, 900-k*300) for k in range(12))
    vectors = tuple(encode(x) for x in samples)
    model = FixedTiming(cfg)
    expected = tuple(encode(y) for pair in samples for y in model.compute(pair))
    invalid = (
        ('LOOP_GAIN', DSP.LOOP_GAIN(KP_SHIFT=21, KI_SHIFT=cfg.ki_shift)),
        ('LOOP_GAIN', DSP.LOOP_GAIN(KP_SHIFT=cfg.kp_shift, KI_SHIFT=21)),
        ('INTEGRAL_LIMIT', DSP.INTEGRAL_LIMIT(VALUE=cfg.step_limit+1)),
        ('STEP_LIMIT', DSP.STEP_LIMIT(VALUE=(cfg.samples_per_symbol-2) << 20)),
        ('FREQ_INIT', DSP.FREQ_INIT(VALUE=cfg.integral_limit+1)),
        ('FREQ_INIT', DSP.FREQ_INIT(VALUE=(-cfg.integral_limit-1) & 0xffffffff)),
        (None, DSP.COMMAND(COMMIT=1, SNAPSHOT=1)),
    )

    async def sequence(ctx):
        """Reset between negative cases so sticky error cannot mask a later failure."""
        for i, (register, value) in enumerate(invalid):
            if i:
                await ctx.reset()
                await program(ctx, cfg, False, start_dsp=False)
            await ctx.check(DSP.name, 'STATUS', 0, mask=7)
            if register is not None:
                await ctx.write(DSP.name, register, value)
                value = DSP.COMMAND(COMMIT=1)
            await ctx.write(DSP.name, 'COMMAND', value)
            await ctx.check(DSP.name, 'STATUS', 4, mask=7)
            await ctx.check(DSP.name, 'SYMBOL_COUNT', 0)
        # Restore valid DSP shadows without committing ADC a second time.
        for op in configuration(cfg, False, start_dsp=False):
            domain, _, register = op.name.rpartition('.')
            if domain == DSP.name and op.kind == 'write':
                await ctx.write(domain, register, op.value)
        await ctx.write(DSP.name, 'COMMAND', DSP.COMMAND(COMMIT=1))
        await ctx.check(DSP.name, 'STATUS', 1, mask=7)
        ticket = ctx.expect('symbols_out', expected)
        await ctx.send('adc_in', vectors)
        await ctx.wait_checked(ticket)
        await check_snapshot(ctx, model, len(samples), False)
        # A second commit must be rejected, leaving the snapshot intact.
        await ctx.write(DSP.name, 'COMMAND', DSP.COMMAND(COMMIT=1))
        await ctx.check(DSP.name, 'STATUS', 5, mask=7)
        await ctx.check(DSP.name, 'SYMBOL_COUNT', model.symbols)
        await ctx.check(ADC.name, 'DROPPED_SAMPLES', 0)

    return Scenario('invalid_configuration', sequence, seed=seed, model_config=asdict(cfg),
                    csr_config=configuration(cfg, False, start_dsp=False),
                    inputs={'adc_in': vectors}, expected={'symbols_out': ()},
                    requirements=('DEMO-DSP-013',))
