"""Measure accepted-edge latency and initiation interval in both equalizer modes."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation
from ..common import EqualizerConfig, FixedAdaptiveEqualizer, configuration, program, check_snapshot


def build(seed=1):
    """With ready high, measure FIR-only and always-adapting eight-tap epochs."""

    period = 10000  # ps; an explicit reproducible scenario clock
    samples = (16000, -12000, 8000, -10000)
    vectors = tuple({'sample': value & 0xffff} for value in samples)
    configs = (EqualizerConfig(adapt=False), EqualizerConfig(power_threshold=0))
    models = tuple(FixedAdaptiveEqualizer(cfg) for cfg in configs)
    expected = tuple(tuple({'result': model.compute(value) & 0xffff} for value in samples)
                     for model in models)

    async def sequence(ctx):
        """Time real input/output transfer edges; preserve independent numerical checks."""
        from cocotb.triggers import RisingEdge, ReadOnly
        from cocotb.utils import get_sim_time

        async def times(queue, count, result):
            for _ in range(count):
                await ctx.receive(queue)
                result.append(int(get_sim_time(unit='ps')))

        async def valid_times(count, result):
            previous = 0
            dut = ctx.tb.dut
            while len(result) < count:
                await RisingEdge(dut.clk_i)
                await ReadOnly()
                if not int(dut.result_ready_i.value):
                    raise AssertionError('latency measurement requires ready high')
                current = int(dut.result_valid_o.value)
                if current and not previous:
                    result.append(int(get_sim_time(unit='ps')))
                previous = current

        # Subscribe once; the queues are drained in each epoch.
        source = ctx.subscribe('samples_in')
        sink = ctx.subscribe('samples_out')
        for epoch, (model, outputs) in enumerate(zip(models, expected)):
            if epoch:
                await program(ctx, model.config, model.initial_taps)
                ticket = ctx.expect('samples_out', outputs)
            else:
                ticket = 'samples_out'
            accepted, transferred, asserted = [], [], []
            await ctx.parallel(ctx.send('samples_in', vectors),
                               times(source, len(vectors), accepted),
                               times(sink, len(outputs), transferred),
                               valid_times(len(outputs), asserted))
            await ctx.wait_checked(ticket)
            n = model.config.taps
            latency = 2*n+3 if model.config.adapt else n+1
            interval = 2*n+5 if model.config.adapt else n+3
            mode = "adaptive" if model.config.adapt else "fir_only"
            for start, end in zip(accepted, asserted):
                ctx.check_measurement(f'{mode}_input_to_valid_ps', end-start,
                                      minimum=latency*period, maximum=latency*period)
            # Ready high makes the next rising edge the actual output transfer.
            for start, end in zip(accepted, transferred):
                ctx.check_measurement(f'{mode}_input_to_output_transfer_ps', end-start,
                                      minimum=(latency+1)*period, maximum=(latency+1)*period)
            for first, second in zip(accepted, accepted[1:]):
                ctx.check_measurement(f'{mode}_initiation_interval_ps', second-first,
                                      minimum=interval*period, maximum=interval*period)
            await check_snapshot(ctx, model, outputs[-1]['result'])

    return Scenario('latency', sequence, seed=seed, clock_periods={'clk_i': period},
                    model_config={'taps': 8, 'modes': 'fir_only,adaptive', 'adaptive_threshold': 0},
                    rtl_parameters={'NumTaps': 8},
                    csr_config=configuration(models[0].config, models[0].initial_taps),
                    inputs={'samples_in': vectors*2},
                    expected={'samples_out': (StreamExpectation(expected[0]),)},
                    requirements=('DEMO-DSP-013',))
