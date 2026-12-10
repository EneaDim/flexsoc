"""Program local CSR banks and predict accepted complex sample transactions."""
from dataclasses import asdict
from pathlib import Path
import sys

from flexsoc.tasks.dv.rtl.functional.tests import Register, Scenario, StreamExpectation

_RUN = Path(__file__).resolve().parents[4]
for _path in (_RUN / 'design/model', _RUN / 'design/rtl/csr/py'):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))
from demo_model import FixedTiming, TimingConfig
import demo_regmap

ADC, DSP = demo_regmap.domain('adc'), demo_regmap.domain('dsp')


def configuration(cfg, loopback, *, start_dsp=True):
    """Program each domain using generated register addresses and field masks."""
    pairs = [(DSP.RECOVERY_CTRL, DSP.RECOVERY_CTRL(EN=int(cfg.enable))),
             (DSP.LOOP_GAIN, DSP.LOOP_GAIN(KP_SHIFT=cfg.kp_shift, KI_SHIFT=cfg.ki_shift)),
             (DSP.PHASE_INIT, DSP.PHASE_INIT(VALUE=cfg.initial_phase)),
             (DSP.FREQ_INIT, DSP.FREQ_INIT(VALUE=cfg.initial_integral & 0xffffffff)),
             (DSP.INTEGRAL_LIMIT, DSP.INTEGRAL_LIMIT(VALUE=cfg.integral_limit)),
             (DSP.STEP_LIMIT, DSP.STEP_LIMIT(VALUE=cfg.step_limit)),
             (ADC.CTRL, ADC.CTRL(EN=1, LOOPBACK=int(loopback)))]
    ops = tuple(Register(kind, reg.path, value) for reg, value in pairs for kind in ('write', 'expect'))
    if start_dsp:
        ops += (Register('write', DSP.COMMAND.path, DSP.COMMAND(COMMIT=1)),
                Register('poll', DSP.STATUS.path, 1, mask=7))
    return ops + (Register('write', ADC.COMMAND.path, ADC.COMMAND(COMMIT=1)),
                  Register('poll', ADC.STATUS.path, 1, mask=7))


def encode(pair):
    """Translate signed integer model values into hardware bit patterns."""
    return {'i': int(pair[0]) & 0xffff, 'q': int(pair[1]) & 0xffff}


def build_case(name, samples, *, cfg=TimingConfig(), loopback=False, factor=2,
               seed=1, stall=False, clock_periods=None):
    """Use complete gearbox words and verify all output and loop snapshots."""
    samples = tuple(tuple(int(x) for x in pair) for pair in samples)
    if len(samples) % factor:
        raise ValueError('scenario needs complete gearbox words')
    model = FixedTiming(cfg)
    expected = tuple(encode(y) for pair in samples for y in model.compute(pair))
    vectors = tuple(encode(x) for x in samples)
    source = 'tx_loopback_in' if loopback else 'adc_in'

    async def sequence(ctx):
        """Send selected source only and verify bit-exact results and CSR telemetry."""
        if stall:
            if not loopback or cfg.initial_phase != 0:
                raise ValueError('stall test requires backpressurable source and zero phase')
            await ctx.set_backpressure('symbols_out', False)
            boundary = max(factor, ((2+factor-1)//factor)*factor)
            await ctx.send(source, vectors[:boundary])
            await ctx.wait_event('clk_dsp_i', 'symbol_valid_o')
            await ctx.hold('symbols_out', 8)
            await ctx.set_backpressure('symbols_out', True)
            await ctx.send(source, vectors[boundary:])
        else:
            await ctx.send(source)
        await ctx.wait_checked('symbols_out')
        await check_snapshot(ctx, model, len(samples), loopback)


    return Scenario(name, sequence, seed=seed, model_config=asdict(cfg),
                    rtl_parameters={'GearboxFactor': factor, 'SamplesPerSymbol': cfg.samples_per_symbol},
                    csr_config=configuration(cfg, loopback), inputs={source: vectors},
                    expected={'symbols_out': (StreamExpectation(expected),)},
                    clock_periods=clock_periods or {}, timeout_us=max(1000, len(samples)))


async def program(ctx, cfg, loopback, *, start_dsp=True):
    """Program two actual local banks after a coordinated reset."""
    for op in configuration(cfg, loopback, start_dsp=start_dsp):
        domain, _, register = op.name.rpartition('.')
        if op.kind == 'write':
            await ctx.write(domain, register, op.value)
        elif op.kind == 'expect':
            await ctx.check(domain, register, op.value)
        else:
            await ctx.poll(domain, register, op.value, mask=op.mask)


async def check_snapshot(ctx, model, count, loopback):
    """Drain complete gearbox words, then compare local-bank snapshots."""
    await ctx.poll(ADC.name, 'TX_SAMPLE_COUNT' if loopback else 'ADC_SAMPLE_COUNT', count, timeout_cycles=300)
    await ctx.poll(ADC.name, 'DSP_FIFO_DEPTH', 0, timeout_cycles=300)
    await ctx.check(ADC.name, 'DROPPED_SAMPLES', 0)
    await ctx.check(ADC.name, 'STATUS', 1)
    await ctx.check(DSP.name, 'STATUS', 1)
    # The first snapshot read must succeed immediately after the command write.
    # Do not insert a delay or poll that would hide a stale first read.
    await ctx.write(DSP.name, 'COMMAND', DSP.COMMAND(SNAPSHOT=1))
    await ctx.check(DSP.name, 'SYMBOL_COUNT', model.symbols)
    await ctx.check(DSP.name, 'TED_ERROR_LO', model.error & 0xffffffff)
    await ctx.check(DSP.name, 'TED_ERROR_HI', (model.error >> 32) & 0xffffffff)
    await ctx.check(DSP.name, 'PHASE_EST', model.position & 0xfffff)
    await ctx.check(DSP.name, 'FREQ_EST', model.integral & 0xffffffff)
    await ctx.check(DSP.name, 'STATUS', 1, mask=7)
