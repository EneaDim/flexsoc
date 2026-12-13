"""External TX ready/valid crosses both asynchronous FIFOs."""
from dataclasses import asdict

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation, Testbench
from ..timing import TimingConfig, check_snapshot, configuration, predict


def build(seed=1):
    """Verify loopback across the two asynchronous FIFO boundaries."""
    # 1. Prepare test-specific configuration, stimulus and expected behavior.
    cfg = TimingConfig()
    factor = 2
    samples = tuple((k * 333 - 5000, 6000 - k * 517) for k in range(32))
    model, vectors, expected = predict(samples, cfg, factor)

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        """Verify every output transfer and the two local CSR snapshots."""
        await tb.send('tx_loopback_in')
        await tb.wait_checked('symbols_out')
        await check_snapshot(tb, model, len(samples), True)

    # 3. Scenario contract: declare configuration and checks for the runner.
    return Scenario(
        'tx_loopback', sequence, seed=seed, model_config=asdict(cfg),
        rtl_parameters={'GearboxFactor': factor, 'SamplesPerSymbol': cfg.samples_per_symbol},
        csr_config=configuration(cfg, True), inputs={'tx_loopback_in': vectors},
        expected={'symbols_out': (StreamExpectation(expected),)},
        timeout_us=max(1000, len(samples)),
    )
