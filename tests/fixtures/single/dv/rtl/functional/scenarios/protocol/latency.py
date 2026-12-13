"""Measure accepted-edge latency and initiation interval in both equalizer modes."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation, Testbench
from ..equalizer import EqualizerConfig, FixedAdaptiveEqualizer, configuration, program, check_snapshot


def build(seed=1):
    """With ready high, measure FIR-only and always-adapting eight-tap epochs."""

    # 1. Prepare test-specific configuration, stimulus and expected behavior.
    period = 20000  # ps; the 50 MHz reference fixture clock
    samples = (16000, -12000, 8000, -10000)
    vectors = tuple({'sample': value & 0xffff} for value in samples)
    configs = (EqualizerConfig(adapt=False), EqualizerConfig(power_threshold=0))
    models = tuple(FixedAdaptiveEqualizer(cfg) for cfg in configs)
    expected = tuple(tuple({'result': model.compute(value) & 0xffff} for value in samples)
                     for model in models)

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        """Time real input/output transfer edges; preserve independent numerical checks."""
        from cocotb.triggers import RisingEdge, ReadOnly
        from cocotb.utils import get_sim_time

        async def times(queue, count, result):
            for _ in range(count):
                await tb.receive(queue)
                result.append(int(get_sim_time(unit='ps')))

        async def valid_times(count, result):
            previous = 0
            dut = tb.dut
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
        source = tb.subscribe('samples_in')
        sink = tb.subscribe('samples_out')
        for epoch, (model, outputs) in enumerate(zip(models, expected)):
            if epoch:
                await program(tb, model.config, model.initial_taps)
                ticket = tb.expect('samples_out', outputs)
            else:
                ticket = 'samples_out'
            accepted, transferred, asserted = [], [], []
            await tb.parallel(tb.send('samples_in', vectors),
                               times(source, len(vectors), accepted),
                               times(sink, len(outputs), transferred),
                               valid_times(len(outputs), asserted))
            await tb.wait_checked(ticket)
            n = model.config.taps
            latency = 2*n+3 if model.config.adapt else n+1
            interval = 2*n+5 if model.config.adapt else n+3
            mode = "adaptive" if model.config.adapt else "fir_only"
            for start, end in zip(accepted, asserted):
                tb.check_measurement(f'{mode}_input_to_valid_ps', end-start,
                                      minimum=latency*period, maximum=latency*period)
            # Ready high makes the next rising edge the actual output transfer.
            for start, end in zip(accepted, transferred):
                tb.check_measurement(f'{mode}_input_to_output_transfer_ps', end-start,
                                      minimum=(latency+1)*period, maximum=(latency+1)*period)
            for first, second in zip(accepted, accepted[1:]):
                tb.check_measurement(f'{mode}_initiation_interval_ps', second-first,
                                      minimum=interval*period, maximum=interval*period)
            await check_snapshot(tb, model, outputs[-1]['result'])

    # 3. Scenario contract: declare configuration and checks for the runner.
    return Scenario('latency', sequence, seed=seed, clock_periods={'clk_i': period},
                    model_config={'taps': 8, 'modes': 'fir_only,adaptive', 'adaptive_threshold': 0},
                    rtl_parameters={'NumTaps': 8},
                    csr_config=configuration(models[0].config, models[0].initial_taps),
                    inputs={'samples_in': vectors*2},
                    expected={'samples_out': (StreamExpectation(expected[0]),)},
                    requirements=('DEMO-DSP-013',))
