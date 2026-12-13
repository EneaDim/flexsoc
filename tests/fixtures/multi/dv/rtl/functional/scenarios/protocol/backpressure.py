"""TX can stop under output backpressure without losing samples."""
from dataclasses import asdict

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation, Testbench
from ..timing import TimingConfig, check_snapshot, configuration, predict


def build(seed=1):
    """Stall the first symbol, release it and verify all remaining transfers."""
    # 1. Prepare test-specific configuration, stimulus and expected behavior.
    cfg = TimingConfig()
    factor = 2
    samples = tuple((k * 333 - 5000, 6000 - k * 517) for k in range(32))
    model, vectors, expected = predict(samples, cfg, factor)

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        """Hold an already valid symbol without losing or duplicating transfers."""
        await tb.set_backpressure('symbols_out', False)
        # Send complete gearbox words up to the first possible output.
        boundary = max(factor, ((2 + factor - 1) // factor) * factor)
        await tb.send('tx_loopback_in', vectors[:boundary])
        await tb.wait_event('clk_dsp_i', 'symbol_valid_o')
        await tb.hold('symbols_out', 8)
        await tb.set_backpressure('symbols_out', True)
        await tb.send('tx_loopback_in', vectors[boundary:])
        await tb.wait_checked('symbols_out')
        await check_snapshot(tb, model, len(samples), True)

    # 3. Scenario contract: declare configuration and checks for the runner.
    return Scenario(
        'backpressure', sequence, seed=seed, model_config=asdict(cfg),
        rtl_parameters={'GearboxFactor': factor, 'SamplesPerSymbol': cfg.samples_per_symbol},
        csr_config=configuration(cfg, True), inputs={'tx_loopback_in': vectors},
        expected={'symbols_out': (StreamExpectation(expected),)},
        timeout_us=max(1000, len(samples)),
    )
