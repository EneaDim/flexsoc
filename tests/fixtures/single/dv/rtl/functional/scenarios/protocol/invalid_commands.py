"""Reject invalid/busy command combinations without changing the active epoch."""
from dataclasses import asdict

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation, Testbench
from ..equalizer import CSR, EqualizerConfig, FixedAdaptiveEqualizer, configuration, program, check_snapshot


def build(seed=1):
    """Each negative case begins with a clear error flag and known snapshot."""
    # 1. Prepare test-specific configuration, stimulus and expected behavior.
    cfg = EqualizerConfig(adapt=False)
    initial = (65536, 0, 0, 0, 0, 0, 0, 0)
    samples = (12000, -9000)
    vectors = tuple({'sample': value & 0xffff} for value in samples)
    model = FixedAdaptiveEqualizer(cfg, initial)
    expected = tuple({'result': model.compute(value) & 0xffff} for value in samples)
    cases = ('target', 'threshold', 'zero_taps', 'combined', 'busy_commit', 'busy_snapshot')

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        """Observe rejection, unchanged snapshot and subsequent bit-exact results."""
        for i, case in enumerate(cases):
            reference = FixedAdaptiveEqualizer(cfg, initial)
            if i:
                await program(tb, cfg, initial)
                ticket = tb.expect('samples_out', expected[:1])
            else:
                ticket = 'samples_out'
            first = reference.compute(samples[0]) & 0xffff
            await tb.send('samples_in', vectors[:1])
            await tb.wait_checked(ticket)
            await check_snapshot(tb, reference, first)
            second = reference.compute(samples[1]) & 0xffff
            ticket = tb.expect('samples_out', expected[1:])
            command = CSR.COMMAND(COMMIT=1)
            busy = case.startswith('busy_')
            # Change a shadow value even for a rejected busy command, so an
            # erroneous commit would destroy the active epoch.
            if case == 'target':
                await tb.write(CSR.TARGET_POWER.path, CSR.TARGET_POWER(VALUE=(1 << 30)+1))
            elif case == 'threshold':
                await tb.write(CSR.POWER_THRESHOLD.path, CSR.POWER_THRESHOLD(VALUE=(1 << 30)+1))
            elif case == 'zero_taps':
                await tb.write(CSR.CTRL.path, CSR.CTRL(EN=1, ADAPT=1))
                await tb.write(CSR.TAP_INIT_0.path, CSR.TAP_INIT_0(VALUE=0))
            elif case == 'combined':
                command = CSR.COMMAND(COMMIT=1, SNAPSHOT=1)
            elif case == 'busy_commit':
                await tb.write(CSR.TAP_INIT_0.path, CSR.TAP_INIT_0(VALUE=32768))
            else:
                command = CSR.COMMAND(SNAPSHOT=1)
            if busy:
                await tb.set_backpressure('samples_out', False)
                await tb.send('samples_in', vectors[1:])
                await tb.wait_event('clk_i', 'result_valid_o')
            await tb.write(CSR.COMMAND.path, command)
            await tb.check(CSR.STATUS.path, 3 if busy else 2, mask=3)
            await tb.check(CSR.SAMPLE_COUNT.path, 1)
            await tb.check(CSR.LAST_RESULT.path, first)
            if busy:
                await tb.hold('samples_out', 2)
                await tb.set_backpressure('samples_out', True)
            else:
                await tb.send('samples_in', vectors[1:])
            await tb.wait_checked(ticket)
            await tb.poll(CSR.STATUS.path, 2, mask=3)
            # A legal idle snapshot still works; it must not clear sticky error.
            await tb.write(CSR.COMMAND.path, CSR.COMMAND(SNAPSHOT=1))
            await tb.check(CSR.SAMPLE_COUNT.path, 2)
            await tb.check(CSR.LAST_RESULT.path, second)
            for k, tap in enumerate(initial):
                await tb.check(CSR.reg(f'TAP_ACTIVE_{k}').path, tap & 0x3ffff)
            await tb.check(CSR.STATUS.path, 2, mask=3)
        await program(tb, cfg, initial)
        await tb.check(CSR.STATUS.path, 0, mask=3)

    # 3. Scenario contract: declare configuration and checks for the runner.
    return Scenario('invalid_commands', sequence, seed=seed, model_config=asdict(cfg),
                    csr_config=configuration(cfg, initial), inputs={'samples_in': vectors*len(cases)},
                    expected={'samples_out': (StreamExpectation(expected[:1]),)},
                    requirements=('DEMO-DSP-014',))
