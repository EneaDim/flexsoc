"""ADC input through both gearbox and timing core."""
from dataclasses import asdict

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation, Testbench
from .timing import TimingConfig, check_snapshot, configuration, predict


def build(seed=1):
    """Exercise nominal ADC-to-DSP transfers and verify final loop state."""
    # 1. Prepare test-specific configuration, stimulus and expected behavior.
    cfg = TimingConfig()
    factor = 2
    samples = tuple((k * 1000 - 5000, 4000 - k * 800) for k in range(12))
    model, vectors, expected = predict(samples, cfg, factor)

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        """Verify every output transfer and the two local CSR snapshots."""
        await tb.send('adc_in')
        await tb.wait_checked('symbols_out')
        await check_snapshot(tb, model, len(samples), False)

    # 3. Scenario contract: declare configuration and checks for the runner.
    return Scenario(
        'smoke', sequence, seed=seed, model_config=asdict(cfg),
        rtl_parameters={'GearboxFactor': factor, 'SamplesPerSymbol': cfg.samples_per_symbol},
        csr_config=configuration(cfg, False), inputs={'adc_in': vectors},
        expected={'symbols_out': (StreamExpectation(expected),)},
        timeout_us=max(1000, len(samples)),
    )
