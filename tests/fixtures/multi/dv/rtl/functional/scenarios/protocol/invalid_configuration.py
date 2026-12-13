"""Exercise the DSP shadow-control rejection and recovery contract."""
from dataclasses import asdict

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, Testbench
from ..timing import ADC, DSP, FixedTiming, TimingConfig, configuration, program, check_snapshot, encode


def build(seed=1):
    """Check every invalid bound, simultaneous command, then a valid one-time commit."""
    # 1. Prepare test-specific configuration, stimulus and expected behavior.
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

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        """Reset between negative cases so sticky error cannot mask a later failure."""
        for i, (register, value) in enumerate(invalid):
            if i:
                await tb.reset()
                await program(tb, cfg, False, start_dsp=False)
            await tb.check(DSP.STATUS.path, 0, mask=7)
            if register is not None:
                await tb.write(DSP.reg(register).path, value)
                value = DSP.COMMAND(COMMIT=1)
            await tb.write(DSP.COMMAND.path, value)
            await tb.check(DSP.STATUS.path, 4, mask=7)
            await tb.check(DSP.SYMBOL_COUNT.path, 0)
        # Restore valid DSP shadows without committing ADC a second time.
        for op in configuration(cfg, False, start_dsp=False):
            domain, _, _ = op.name.rpartition('.')
            if domain == DSP.name and op.kind == 'write':
                await tb.write(op.name, op.value)
        await tb.write(DSP.COMMAND.path, DSP.COMMAND(COMMIT=1))
        await tb.check(DSP.STATUS.path, 1, mask=7)
        ticket = tb.expect('symbols_out', expected)
        await tb.send('adc_in', vectors)
        await tb.wait_checked(ticket)
        await check_snapshot(tb, model, len(samples), False)
        # A second commit must be rejected, leaving the snapshot intact.
        await tb.write(DSP.COMMAND.path, DSP.COMMAND(COMMIT=1))
        await tb.check(DSP.STATUS.path, 5, mask=7)
        await tb.check(DSP.SYMBOL_COUNT.path, model.symbols)
        await tb.check(ADC.DROPPED_SAMPLES.path, 0)

    # 3. Scenario contract: declare configuration and checks for the runner.
    return Scenario('invalid_configuration', sequence, seed=seed, model_config=asdict(cfg),
                    csr_config=configuration(cfg, False, start_dsp=False),
                    inputs={'adc_in': vectors}, expected={'symbols_out': ()},
                    requirements=('DEMO-DSP-013',))
