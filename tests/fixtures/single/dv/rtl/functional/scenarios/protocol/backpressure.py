"""Hold the first result and confirm no duplicate or lost transfer."""
from dataclasses import asdict

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation, Testbench
from ..equalizer import EqualizerConfig, check_snapshot, configuration, predict


def build(seed=1):
    """Stall the first output before allowing the remaining transfers."""
    # 1. Prepare test-specific configuration, stimulus and expected behavior.
    cfg = EqualizerConfig()
    samples = (12000, -10000, 15000, 0)
    reference, inputs, expected = predict(samples, cfg)

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        """Check every output transfer and the final coherent CSR snapshot."""
        # Stall an already valid result for five cycles, then release it.
        await tb.set_backpressure('samples_out', False)
        await tb.send('samples_in', inputs[:1])
        await tb.wait_event('clk_i', 'result_valid_o')
        await tb.hold('samples_out', 5)
        await tb.set_backpressure('samples_out', True)
        await tb.send('samples_in', inputs[1:])
        await tb.wait_checked('samples_out')
        await check_snapshot(tb, reference, expected[-1]['result'])

    # 3. Scenario contract: declare configuration and checks for the runner.
    return Scenario(
        'backpressure', sequence, seed=seed,
        model_config=asdict(cfg),
        rtl_parameters={'NumTaps': cfg.taps} if cfg.taps != 8 else {},
        csr_config=configuration(cfg, reference.initial_taps),
        inputs={'samples_in': inputs},
        expected={'samples_out': (StreamExpectation(expected),)},
        timeout_us=max(1000, len(samples) * 2),
    )
