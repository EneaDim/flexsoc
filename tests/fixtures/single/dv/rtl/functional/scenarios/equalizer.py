"""Equalizer-specific CSR encoders, reference predictions and snapshot checks."""
from pathlib import Path
import sys

from flexsoc.tasks.dv.rtl.functional.tests import Register

_RUN = Path(__file__).resolve().parents[4]
for _path in (_RUN / 'design/model', _RUN / 'design/rtl/csr/py'):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))
from demo_model import EqualizerConfig, FixedAdaptiveEqualizer
import demo_regmap

CSR = demo_regmap.PRIMARY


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


def predict(samples, cfg, initial=None):
    """Encode signed samples and predict outputs without observing the DUT."""
    reference = FixedAdaptiveEqualizer(cfg, initial)
    samples = tuple(int(value) for value in samples)
    inputs = tuple({'sample': value & 0xffff} for value in samples)
    expected = tuple({'result': reference.compute(value) & 0xffff} for value in samples)
    return reference, inputs, expected


async def program(ctx, cfg, initial):
    """Apply a complete new shadow configuration using the actual CSR transport."""
    for op in configuration(cfg, initial):
        _, _, register = op.name.rpartition('.')
        if op.kind == 'write':
            await ctx.write(CSR.name, register, op.value)
        elif op.kind == 'expect':
            await ctx.check(CSR.name, register, op.value)
        else:
            await ctx.poll(CSR.name, register, op.value, mask=op.mask)


async def check_snapshot(ctx, reference, last_result):
    """Compare coherent tap vector, counters and output at a quiescent boundary."""
    await ctx.poll(CSR.name, 'STATUS', 0, mask=3)
    # The first snapshot read must succeed immediately after the command write.
    # Do not insert a delay or poll that would hide a stale first read.
    await ctx.write(CSR.name, 'COMMAND', CSR.COMMAND(SNAPSHOT=1))
    for k, tap in enumerate(reference.taps):
        await ctx.check(CSR.name, f'TAP_ACTIVE_{k}', tap & 0x3ffff)
    await ctx.check(CSR.name, 'LAST_RESULT', last_result)
    await ctx.check(CSR.name, 'SAMPLE_COUNT', reference.samples & 0xffffffff)
    await ctx.check(CSR.name, 'UPDATE_COUNT', reference.updates & 0xffffffff)
    await ctx.check(CSR.name, 'SAT_COUNT', reference.clips & 0xffffffff)
    await ctx.check(CSR.name, 'STATUS', 0, mask=3)
