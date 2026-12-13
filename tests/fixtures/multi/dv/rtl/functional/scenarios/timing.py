"""Program local CSR banks and predict accepted complex sample transactions."""
from flexsoc.tasks.dv.rtl.functional.tests import Register, Testbench

from demo_model import FixedTiming, TimingConfig
import demo_regmap

ADC, DSP = demo_regmap.domain('adc'), demo_regmap.domain('dsp')


# 1. Map functional intent to separate DSP and ADC CSR banks.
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


# 2. Convert signed I/Q values and predict the independent output stream.
def encode(pair):
    """Translate signed integer model values into hardware bit patterns."""
    return {'i': int(pair[0]) & 0xffff, 'q': int(pair[1]) & 0xffff}


def predict(samples, cfg, factor=2):
    """Encode complete gearbox words and predict symbols without observing the DUT."""
    samples = tuple(tuple(int(x) for x in pair) for pair in samples)
    if len(samples) % factor:
        raise ValueError('scenario needs complete gearbox words')
    model = FixedTiming(cfg)
    expected = tuple(encode(y) for pair in samples for y in model.compute(pair))
    vectors = tuple(encode(x) for x in samples)
    return model, vectors, expected


# 3. Apply the ordered two-bank configuration through the real transport.
async def program(tb: Testbench, cfg, loopback, *, start_dsp=True):
    """Program two actual local banks after a coordinated reset."""
    for op in configuration(cfg, loopback, start_dsp=start_dsp):
        if op.kind == 'write':
            await tb.write(op.name, op.value)
        elif op.kind == 'expect':
            await tb.check(op.name, op.value)
        else:
            await tb.poll(op.name, op.value, mask=op.mask, timeout_cycles=op.timeout_cycles)


# 4. Check FIFO drainage, local status and the coherent DSP snapshot.
async def check_snapshot(tb: Testbench, model, count, loopback):
    """Drain complete gearbox words, then compare local-bank snapshots."""
    await tb.poll(ADC.TX_SAMPLE_COUNT.path if loopback else ADC.ADC_SAMPLE_COUNT.path, count, timeout_cycles=300)
    await tb.poll(ADC.DSP_FIFO_DEPTH.path, 0, timeout_cycles=300)
    await tb.check(ADC.DROPPED_SAMPLES.path, 0)
    await tb.check(ADC.STATUS.path, 1)
    await tb.check(DSP.STATUS.path, 1)
    # The first snapshot read must succeed immediately after the command write.
    # Do not insert a delay or poll that would hide a stale first read.
    await tb.write(DSP.COMMAND.path, DSP.COMMAND(SNAPSHOT=1))
    await tb.check(DSP.SYMBOL_COUNT.path, model.symbols)
    await tb.check(DSP.TED_ERROR_LO.path, model.error & 0xffffffff)
    await tb.check(DSP.TED_ERROR_HI.path, (model.error >> 32) & 0xffffffff)
    await tb.check(DSP.PHASE_EST.path, model.position & 0xfffff)
    await tb.check(DSP.FREQ_EST.path, model.integral & 0xffffffff)
    await tb.check(DSP.STATUS.path, 1, mask=7)
