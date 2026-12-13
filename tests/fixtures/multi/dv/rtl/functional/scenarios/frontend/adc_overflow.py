"""Prove loss accounting with a real valid-only ADC and a stopped DSP."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, Testbench
from ..timing import ADC, DSP, FixedTiming, TimingConfig, configuration, program, check_snapshot, encode


def build(seed=1):
    """Fill a four-word FIFO plus one pending gearbox word, then force loss."""
    # 1. Prepare test-specific configuration, stimulus and expected behavior.
    cfg = TimingConfig()
    vectors = tuple(encode((k, -k)) for k in range(32))
    recovery_samples = tuple((k*1000,-k*900) for k in range(12))
    recovery = tuple(encode(x) for x in recovery_samples)
    model = FixedTiming(cfg)
    expected = tuple(encode(y) for pair in recovery_samples for y in model.compute(pair))

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        """Check actual losses, then restart all FIFO endpoints and timing state."""
        await tb.send('adc_in', vectors)
        await tb.poll(ADC.ADC_SAMPLE_COUNT.path, 32)
        await tb.check(ADC.DROPPED_SAMPLES.path, 22)
        await tb.check(ADC.STATUS.path, 3)
        await tb.poll(DSP.STATUS.path, 2, mask=7)
        # A DSP commit after the discontinuity must be rejected.
        await tb.write(DSP.COMMAND.path, DSP.COMMAND(COMMIT=1))
        await tb.poll(DSP.STATUS.path, 6, mask=7)
        await tb.reset()
        await program(tb, cfg, False)
        ticket = tb.expect('symbols_out', expected)
        await tb.send('adc_in', recovery)
        await tb.wait_checked(ticket)
        await check_snapshot(tb, model, len(recovery), False)

    # 3. Scenario contract: declare configuration and checks for the runner.
    return Scenario('adc_overflow', sequence, seed=seed,
                    rtl_parameters={'AdcFifoDepth': 4, 'GearboxFactor': 2},
                    csr_config=configuration(cfg, False, start_dsp=False),
                    inputs={'adc_in': vectors+recovery}, expected={'symbols_out': ()})
