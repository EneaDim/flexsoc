"""Reject invalid/busy command combinations without changing the active epoch."""
from dataclasses import asdict

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation
from ..equalizer import CSR, EqualizerConfig, FixedAdaptiveEqualizer, configuration, program, check_snapshot


def build(seed=1):
    """Each negative case begins with a clear error flag and known snapshot."""
    cfg = EqualizerConfig(adapt=False)
    initial = (65536, 0, 0, 0, 0, 0, 0, 0)
    samples = (12000, -9000)
    vectors = tuple({'sample': value & 0xffff} for value in samples)
    model = FixedAdaptiveEqualizer(cfg, initial)
    expected = tuple({'result': model.compute(value) & 0xffff} for value in samples)
    cases = ('target', 'threshold', 'zero_taps', 'combined', 'busy_commit', 'busy_snapshot')

    async def sequence(ctx):
        """Observe rejection, unchanged snapshot and subsequent bit-exact results."""
        for i, case in enumerate(cases):
            reference = FixedAdaptiveEqualizer(cfg, initial)
            if i:
                await program(ctx, cfg, initial)
                ticket = ctx.expect('samples_out', expected[:1])
            else:
                ticket = 'samples_out'
            first = reference.compute(samples[0]) & 0xffff
            await ctx.send('samples_in', vectors[:1])
            await ctx.wait_checked(ticket)
            await check_snapshot(ctx, reference, first)
            second = reference.compute(samples[1]) & 0xffff
            ticket = ctx.expect('samples_out', expected[1:])
            command = CSR.COMMAND(COMMIT=1)
            busy = case.startswith('busy_')
            # Change a shadow value even for a rejected busy command, so an
            # erroneous commit would destroy the active epoch.
            if case == 'target':
                await ctx.write(CSR.name, 'TARGET_POWER', CSR.TARGET_POWER(VALUE=(1 << 30)+1))
            elif case == 'threshold':
                await ctx.write(CSR.name, 'POWER_THRESHOLD', CSR.POWER_THRESHOLD(VALUE=(1 << 30)+1))
            elif case == 'zero_taps':
                await ctx.write(CSR.name, 'CTRL', CSR.CTRL(EN=1, ADAPT=1))
                await ctx.write(CSR.name, 'TAP_INIT_0', CSR.TAP_INIT_0(VALUE=0))
            elif case == 'combined':
                command = CSR.COMMAND(COMMIT=1, SNAPSHOT=1)
            elif case == 'busy_commit':
                await ctx.write(CSR.name, 'TAP_INIT_0', CSR.TAP_INIT_0(VALUE=32768))
            else:
                command = CSR.COMMAND(SNAPSHOT=1)
            if busy:
                await ctx.set_backpressure('samples_out', False)
                await ctx.send('samples_in', vectors[1:])
                await ctx.wait_event('clk_i', 'result_valid_o')
            await ctx.write(CSR.name, 'COMMAND', command)
            await ctx.check(CSR.name, 'STATUS', 3 if busy else 2, mask=3)
            await ctx.check(CSR.name, 'SAMPLE_COUNT', 1)
            await ctx.check(CSR.name, 'LAST_RESULT', first)
            if busy:
                await ctx.hold('samples_out', 2)
                await ctx.set_backpressure('samples_out', True)
            else:
                await ctx.send('samples_in', vectors[1:])
            await ctx.wait_checked(ticket)
            await ctx.poll(CSR.name, 'STATUS', 2, mask=3)
            # A legal idle snapshot still works; it must not clear sticky error.
            await ctx.write(CSR.name, 'COMMAND', CSR.COMMAND(SNAPSHOT=1))
            await ctx.check(CSR.name, 'SAMPLE_COUNT', 2)
            await ctx.check(CSR.name, 'LAST_RESULT', second)
            for k, tap in enumerate(initial):
                await ctx.check(CSR.name, f'TAP_ACTIVE_{k}', tap & 0x3ffff)
            await ctx.check(CSR.name, 'STATUS', 2, mask=3)
        await program(ctx, cfg, initial)
        await ctx.check(CSR.name, 'STATUS', 0, mask=3)

    return Scenario('invalid_commands', sequence, seed=seed, model_config=asdict(cfg),
                    csr_config=configuration(cfg, initial), inputs={'samples_in': vectors*len(cases)},
                    expected={'samples_out': (StreamExpectation(expected[:1]),)},
                    requirements=('DEMO-DSP-014',))
