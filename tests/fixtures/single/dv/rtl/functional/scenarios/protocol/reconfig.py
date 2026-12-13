"""Commit a new independent filter epoch after the old output is checked."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation, Testbench
from ..equalizer import EqualizerConfig, FixedAdaptiveEqualizer, configuration, program, check_snapshot


def build(seed=1):
    """Prove both a real reconfiguration and a cleared delay line."""
    # 1. Prepare test-specific configuration, stimulus and expected behavior.
    first, second = FixedAdaptiveEqualizer(), FixedAdaptiveEqualizer(EqualizerConfig(adapt=False), (32768,-16384,0,0,0,0,0,0))
    x1, x2 = (20000,-15000,10000), (16000,0,-16000,0)
    y1 = tuple({'result': first.compute(x)&0xffff} for x in x1)
    y2 = tuple({'result': second.compute(x)&0xffff} for x in x2)
    a = tuple({'sample': x&0xffff} for x in x1)
    b = tuple({'sample': x&0xffff} for x in x2)

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        """Commit only after the previous results and snapshot have passed."""
        await tb.send('samples_in', a)
        await tb.wait_checked('samples_out')
        await check_snapshot(tb, first, y1[-1]['result'])
        await program(tb, second.config, second.initial_taps)
        ticket = tb.expect('samples_out', y2)
        await tb.send('samples_in', b)
        await tb.wait_checked(ticket)
        await check_snapshot(tb, second, y2[-1]['result'])

    # 3. Scenario contract: declare configuration and checks for the runner.
    return Scenario('reconfig', sequence, seed=seed, csr_config=configuration(first.config, first.initial_taps),
                    inputs={'samples_in': a+b}, expected={'samples_out': (StreamExpectation(y1),)})
