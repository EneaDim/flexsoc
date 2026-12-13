"""Reject live switching; switch cleanly only after coordinated reset."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation, Testbench
from ..timing import ADC, FixedTiming, TimingConfig, configuration, program, check_snapshot, encode


def build(seed=1):
    """Verify two independent epochs and ignore unselected ADC data in loopback."""
    # 1. Prepare test-specific configuration, stimulus and expected behavior.
    cfg = TimingConfig()
    model = FixedTiming(cfg)
    samples = tuple((k*1000-5000,4000-k*800) for k in range(12))
    records = tuple(encode(x) for x in samples)
    noise = tuple(encode((-i,-q)) for i,q in samples)
    expected = tuple(encode(y) for pair in samples for y in model.compute(pair))

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        """Finish the ADC epoch before reset; exercise both inputs in loopback."""
        await tb.send('adc_in', records)
        await tb.wait_checked('symbols_out')
        await check_snapshot(tb, model, len(records), False)
        await tb.write(ADC.CTRL.path, ADC.CTRL(EN=1, LOOPBACK=1))
        await tb.write(ADC.COMMAND.path, ADC.COMMAND(COMMIT=1))
        await tb.poll(ADC.STATUS.path, 5, mask=7)
        await tb.reset()
        await program(tb, cfg, True)
        ticket = tb.expect('symbols_out', expected)
        await tb.parallel(tb.send('tx_loopback_in', records), tb.send('adc_in', noise))
        await tb.wait_checked(ticket)
        await check_snapshot(tb, model, len(records), True)
        await tb.check(ADC.ADC_SAMPLE_COUNT.path, 0)

    # 3. Scenario contract: declare configuration and checks for the runner.
    return Scenario('source_switch', sequence, seed=seed, csr_config=configuration(cfg, False),
                    inputs={'adc_in': records+noise, 'tx_loopback_in': records},
                    expected={'symbols_out': (StreamExpectation(expected),)})
