"""Reset the accepted-sample state between two identical independent epochs."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation, Testbench
from ..equalizer import FixedAdaptiveEqualizer, configuration, program, check_snapshot


def build(seed=1):
    """A reset restores the default filter and requires a fresh commit."""
    # 1. Prepare test-specific configuration, stimulus and expected behavior.
    m = FixedAdaptiveEqualizer()
    x = (16000,-16000,14000,0)
    vectors = tuple({'sample': v&0xffff} for v in x)
    expected = tuple({'result': m.compute(v)&0xffff} for v in x)

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        """Complete first epoch, reset, then prove the same results and state."""
        await tb.send('samples_in', vectors)
        await tb.wait_checked('samples_out')
        await check_snapshot(tb, m, expected[-1]['result'])
        await tb.reset()
        await program(tb, m.config, m.initial_taps)
        ticket = tb.expect('samples_out', expected)
        await tb.send('samples_in', vectors)
        await tb.wait_checked(ticket)
        await check_snapshot(tb, m, expected[-1]['result'])

    # 3. Scenario contract: declare configuration and checks for the runner.
    return Scenario('reset', sequence, seed=seed, csr_config=configuration(m.config,m.initial_taps),
                    inputs={'samples_in': vectors+vectors}, expected={'samples_out': (StreamExpectation(expected),)})
