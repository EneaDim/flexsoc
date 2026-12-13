"""Equalizer-specific CSR encoders, reference predictions and snapshot checks."""
from flexsoc.tasks.dv.rtl.functional.tests import Register, Testbench

from demo_model import EqualizerConfig, FixedAdaptiveEqualizer
import demo_regmap

CSR = demo_regmap.PRIMARY


# 1. Map functional intent to ordered CSR writes, readback and commit.
def configuration(cfg, initial):
    """Use generated register encoders for every shadow write and commit."""
    pairs = [(CSR.CTRL, CSR.CTRL(EN=1, ADAPT=int(cfg.adapt))),
             (CSR.ADAPT_CFG, CSR.ADAPT_CFG(STEP_SHIFT=cfg.step_shift,
                                          LOOP_SHIFT=cfg.loop_shift, POWER_SHIFT=cfg.power_shift)),
             (CSR.TARGET_POWER, CSR.TARGET_POWER(VALUE=cfg.target_power)),
             (CSR.POWER_THRESHOLD, CSR.POWER_THRESHOLD(VALUE=cfg.power_threshold))]
    for k in range(8):
        reg = getattr(CSR, f'TAP_INIT_{k}')
        pairs.append((reg, reg(VALUE=(initial[k] if k < len(initial) else 0) & 0x3ffff)))
    return tuple(Register(kind, reg.path, value) for reg, value in pairs for kind in ('write', 'expect')) + (
        Register('write', CSR.COMMAND.path, CSR.COMMAND(COMMIT=1)),
        Register('poll', CSR.STATUS.path, 0, mask=3),)


# 2. Build independent numerical expectations; no DUT access.
def predict(samples, cfg, initial=None):
    """Encode signed samples and predict outputs without observing the DUT."""
    reference = FixedAdaptiveEqualizer(cfg, initial)
    samples = tuple(int(value) for value in samples)
    inputs = tuple({'sample': value & 0xffff} for value in samples)
    expected = tuple({'result': reference.compute(value) & 0xffff} for value in samples)
    return reference, inputs, expected


# 3. Apply the same CSR configuration during a live simulation.
async def program(tb: Testbench, cfg, initial):
    """Apply a complete new shadow configuration using the actual CSR transport."""
    for op in configuration(cfg, initial):
        if op.kind == 'write':
            await tb.write(op.name, op.value)
        elif op.kind == 'expect':
            await tb.check(op.name, op.value)
        else:
            await tb.poll(op.name, op.value, mask=op.mask, timeout_cycles=op.timeout_cycles)


# 4. Check the actual hardware state against the independent reference.
async def check_snapshot(tb: Testbench, reference, last_result):
    """Compare coherent tap vector, counters and output at a quiescent boundary."""
    await tb.poll(CSR.STATUS.path, 0, mask=3)
    # The first snapshot read must succeed immediately after the command write.
    # Do not insert a delay or poll that would hide a stale first read.
    await tb.write(CSR.COMMAND.path, CSR.COMMAND(SNAPSHOT=1))
    for k, tap in enumerate(reference.taps):
        await tb.check(getattr(CSR, f'TAP_ACTIVE_{k}').path, tap & 0x3ffff)
    await tb.check(CSR.LAST_RESULT.path, last_result)
    await tb.check(CSR.SAMPLE_COUNT.path, reference.samples & 0xffffffff)
    await tb.check(CSR.UPDATE_COUNT.path, reference.updates & 0xffffffff)
    await tb.check(CSR.SAT_COUNT.path, reference.clips & 0xffffffff)
    await tb.check(CSR.STATUS.path, 0, mask=3)
