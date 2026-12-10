"""Measure nominal ADC-to-DSP service and observe the timing-core input handshake."""
from dataclasses import asdict

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation
from ..common import FixedTiming, TimingConfig, configuration, check_snapshot, encode


def build(seed=1):
    """Use a sustained ADC stream at 10 ns and a 4 ns DSP clock, ready high."""
    cfg = TimingConfig()
    adc_period, dsp_period = 10000, 4000  # ps
    samples = tuple((k*97-3000, 2000-k*53) for k in range(64))
    vectors = tuple(encode(x) for x in samples)
    model = FixedTiming(cfg)
    expected = tuple(encode(y) for pair in samples for y in model.compute(pair))

    async def sequence(ctx):
        """Measure actual pre-edge ready/valid and verify every output with the model."""
        from cocotb.triggers import FallingEdge, RisingEdge, Timer, ReadOnly
        from cocotb.utils import get_sim_time

        accepted, processed = [], []
        adc = ctx.subscribe('adc_in')
        # This authored microarchitecture test intentionally observes the
        # stable timing-core scope used by the waveform and FPV fixtures.
        dut = ctx.tb.dut
        timing = dut.u_dut.u_core.u_timing

        async def input_times():
            for _ in vectors:
                await ctx.receive(adc)
                accepted.append(int(get_sim_time(unit='ps')))

        async def timing_input():
            # Sample settled values just before each DSP rising edge, using
            # the same phase convention as the existing passive stream monitor.
            while len(processed) < len(vectors):
                await FallingEdge(dut.clk_dsp_i)
                await Timer(dsp_period//2-1, unit='ps')
                await ReadOnly()
                ready = int(timing.ready_o.value)
                valid = int(timing.valid_i.value)
                await RisingEdge(dut.clk_dsp_i)
                ctx.check_measurement('timing_ready_no_stall', ready, minimum=1, maximum=1)
                if valid and ready:
                    processed.append(int(get_sim_time(unit='ps')))

        await ctx.parallel(ctx.send('adc_in', vectors), input_times(), timing_input())
        await ctx.wait_checked('symbols_out')
        ctx.check_measurement('adc_stream_span_ps', accepted[-1]-accepted[0],
                              minimum=(len(vectors)-1)*adc_period,
                              maximum=(len(vectors)-1)*adc_period)
        # Allow eight DSP cycles for bounded gearbox/FIFO startup and drain.
        # This is a declared nominal simulation budget, not physical timing.
        ctx.check_measurement('adc_to_dsp_service_ps', processed[-1]-accepted[0],
                              minimum=0, maximum=len(vectors)*adc_period+8*dsp_period)
        await check_snapshot(ctx, model, len(samples), False)

    return Scenario('throughput', sequence, seed=seed, model_config=asdict(cfg),
                    clock_periods={'clk_adc_i': adc_period, 'clk_dsp_i': dsp_period},
                    csr_config=configuration(cfg, False), inputs={'adc_in': vectors},
                    expected={'symbols_out': (StreamExpectation(expected),)},
                    requirements=('DEMO-DSP-014',))
