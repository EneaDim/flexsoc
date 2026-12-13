"""Exercise a non-default rational clock relationship."""
from dataclasses import asdict

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation, Testbench
from ..timing import TimingConfig, check_snapshot, configuration, predict


def build(seed=1):
    """Send unique TX samples across independent clock domains."""
    # 1. Prepare test-specific configuration, stimulus and expected behavior.
    cfg = TimingConfig()
    factor = 1
    samples = tuple((k * 233 - 5000, 6000 - k * 317) for k in range(48))
    model, vectors, expected = predict(samples, cfg, factor)

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        """Verify every output transfer and the two local CSR snapshots."""
        await tb.send('tx_loopback_in')
        await tb.wait_checked('symbols_out')
        await check_snapshot(tb, model, len(samples), True)

    # 3. Scenario contract: declare configuration and checks for the runner.
    return Scenario(
        'async_clocks', sequence, seed=seed, model_config=asdict(cfg),
        rtl_parameters={'GearboxFactor': factor, 'SamplesPerSymbol': cfg.samples_per_symbol},
        csr_config=configuration(cfg, True), inputs={'tx_loopback_in': vectors},
        expected={'symbols_out': (StreamExpectation(expected),)},
        clock_periods={'clk_tx_i': 6000, 'clk_adc_i': 14000, 'clk_dsp_i': 5000},  # ps
        timeout_us=max(1000, len(samples)),
    )
