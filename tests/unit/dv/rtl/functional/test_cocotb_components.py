"""Pure runtime contracts; simulator behavior is tested with real EDA."""
import ast
import pytest
from flexsoc.tasks.dv.rtl.functional.tests import (RunArtifacts, Scenario, Scoreboard,
                                                    Testbench as RuntimeTestbench,
                                                    TestContext as RuntimeTestContext)
from flexsoc.templates.engine import templates


def test_scoreboard_compares_actual_values_and_masks():
    """Count actual comparisons, including explicit failed checks and zero masks."""
    scoreboard = Scoreboard()
    scoreboard.compare("result", 0x112, 0x12, mask=0xff)
    scoreboard.compare("ignored", 1, 2, mask=0)
    with pytest.raises(AssertionError, match="result"):
        scoreboard.compare("result", 1, 2)
    assert (scoreboard.executed, scoreboard.failed) == (3, 1)


def test_generated_scaffold_imports_shared_runtime():
    """Only structural bindings are rendered into the authored workspace."""
    source = templates.render("dv/rtl/functional/tb/cocotb/tb.py.j2", clocks=[],
        resets=[], csr_bindings=[], driver_class="RegIfaceDriver", input_bindings=[], output_bindings=[], inputs="()", outputs="()")
    ast.parse(source)
    assert "from support import Testbench" in source
    assert "await ScenarioRunner().run(dut, build_tb)" in source
    assert "drivers." not in source and ".vec" not in source


@pytest.mark.parametrize("driver_class", ("RegIfaceDriver", "TLULDriver", "AXILiteDriver"))
def test_rendered_tb_groups_real_bindings_and_scoreboard(driver_class):
    """Render complete conditional sections without invented DUT interfaces."""
    source = templates.render(
        "dv/rtl/functional/tb/cocotb/tb.py.j2",
        clocks=[("'clk'", 10000, "True")],
        resets=[("'main'", "'clk'", "'rst_n'", "True")],
        csr_bindings=[dict(name="'ctrl'", clock="'clk'", reset="'rst_n'", active_low="True")],
        driver_class=driver_class,
        input_bindings=[dict(name="'source'", clock="'clk'", valid="'in_valid'",
                             ready="None", fields="{'data': 'in_data'}")],
        output_bindings=[dict(name="'sink'", clock="'clk'", valid="'out_valid'",
                              ready="'out_ready'", fields="{'result': 'out_data'}")],
        inputs="('in_valid', 'in_data', 'out_ready')", outputs="('out_valid', 'out_data')",
    )
    ast.parse(source)
    sections = ("Testbench and scoreboard", "Clock and reset", "CSR control",
                "Input driving", "Output monitoring", "Simulation entry point")
    assert [source.index(section) for section in sections] == sorted(source.index(section) for section in sections)
    assert "scoreboard=scoreboard" in source
    assert f"from support import {driver_class}" in source
    assert ("reset=getattr(dut, 'rst_n')" in source) == (driver_class == "AXILiteDriver")
    assert "'source', direction='input'" in source
    assert "'sink', direction='output'" in source
    assert "from flexsoc" not in source


def test_measurement_checks_bounds_and_actual_failure():
    """Use the real runtime scoreboard with artifact recording disabled."""
    async def sequence(ctx):
        pass

    scoreboard = Scoreboard()
    tb = RuntimeTestbench(None, Scenario("measurement", sequence), inputs=(),
                          outputs=(), scoreboard=scoreboard)
    tb.artifacts = RunArtifacts(None, tb)
    ctx = RuntimeTestContext(tb)
    assert ctx is tb and ctx.tb is tb
    ctx.check_measurement("latency", 10, minimum=10, maximum=10)
    with pytest.raises(AssertionError, match="latency"):
        ctx.check_measurement("latency", 11, minimum=10, maximum=10)
    with pytest.raises(ValueError):
        ctx.check_measurement("latency", True, minimum=0, maximum=1)
    with pytest.raises(ValueError):
        ctx.check_measurement("latency", 10, minimum=11, maximum=10)
    assert (scoreboard.executed, scoreboard.failed) == (2, 1)


def test_authored_functional_exports_remain_available():
    """Preserve the public imports used by authored and packaged testbenches."""
    from flexsoc.tasks.dv.rtl.functional import runtime, scenario, tests, waveform

    for module, names in (
        (runtime, ("Scoreboard", "CSRDriver", "RegIfaceDriver", "TLULDriver",
                   "AXILiteDriver", "CycleDriver", "StreamBinding", "StreamDriver",
                   "StreamSink", "StreamMonitor", "RunArtifacts", "Testbench",
                   "TestContext", "ScenarioRunner")),
        (scenario, ("Register", "Scenario", "StreamExpectation", "is_scenario_module",
                    "scenario_sources", "load_scenario")),
        (waveform, ("WaveSignal", "WaveformViewer")),
    ):
        for name in names:
            assert getattr(tests, name) is getattr(module, name)


def test_testbench_exposes_scenario_data_without_a_context_wrapper():
    """Keep authored payloads distinct from physical boundary pin names."""
    async def sequence(tb: RuntimeTestbench):
        pass

    scenario = Scenario("example", sequence, inputs={"source": ({"data": 7},)},
                        model_config={"width": 8}, rtl_parameters={"WIDTH": 8}, seed=9)
    tb = RuntimeTestbench(None, scenario, inputs=("in_data",), outputs=("out_data",),
                          scoreboard=Scoreboard())
    assert tb.inputs is scenario.inputs
    assert tb.input_ports == {"in_data"}
    assert tb.model_config is scenario.model_config
    assert tb.rtl_parameters is scenario.rtl_parameters
    assert tb.seed == 9 and tb.tickets == {}
    assert RuntimeTestContext(tb) is tb


@pytest.mark.parametrize("ready", [None, "out_ready"])
def test_stream_binding_keeps_independent_monitor_and_pin_ownership(ready):
    """Exercise the actual binding logic without launching a simulator."""
    from types import SimpleNamespace

    async def sequence(tb):
        pass

    tb = RuntimeTestbench(SimpleNamespace(clk=object()), Scenario("streams", sequence,
        expected={"sink": ()}, clock_periods={"clk": 8000}),
        inputs=("in_valid", "in_data", "out_ready"),
        outputs=("in_ready", "out_valid", "out_data"))
    tb.add_clock("clk", 10000, driven=True)
    tb.add_stream("source", direction="input", clock="clk", valid="in_valid",
                  ready="in_ready", fields={"data": "in_data"})
    tb.add_stream("sink", direction="output", clock="clk", valid="out_valid",
                  ready=ready, fields={"data": "out_data"})
    tb.validate()
    assert tb.monitors["source"].binding is tb.sources["source"].binding
    assert tb.monitors["source"].period_ps == tb.sources["source"].period_ps == 8000
    assert tb.monitors["sink"].output and not tb.monitors["source"].output
    assert set(tb.sinks) == ({"sink"} if ready else set())
    if ready:
        assert tb.sinks["sink"].binding is tb.monitors["sink"].binding
    assert tb.owned_pins == {"in_valid", "in_data"} | ({ready} if ready else set())
    with pytest.raises(ValueError, match="duplicate stream"):
        tb.add_stream("source", direction="input", clock="clk", valid="in_valid",
                      ready="in_ready", fields={"data": "in_data"})
    with pytest.raises(ValueError, match="conflicting source"):
        tb.add_stream("other", direction="input", clock="clk", valid="in_valid",
                      ready="in_ready", fields={"data": "in_data"})


def test_generic_scenario_template_is_explicit_and_unfinished(tmp_path):
    """Render the real template; it must not accept an empty fake test."""
    source = templates.render("dv/rtl/functional/tests/scenario.py.j2", top="demo",
        clock_names=["clk"], csr_names=[], input_interfaces=["source"],
        output_interfaces=["sink"], interface_fields={"source": ["data"], "sink": ["result"]})
    assert '"source": None,  # data' in source
    assert '"sink": None,  # result' in source
    assert "await tb.send(\"source\")" in source
    assert "await tb.wait_checked(\"sink\")" in source
    assert "Register(" not in source
    from flexsoc.tasks.dv.rtl.functional.support_files import prepare_support
    from flexsoc.tasks.dv.rtl.functional.scenario import load_scenario
    root = tmp_path / "dv/rtl/functional"
    prepare_support(root)
    scenarios = root / "scenarios"
    scenarios.mkdir()
    (scenarios / "__init__.py").write_text("")
    (scenarios / "functional.py").write_text(source)
    with pytest.raises(NotImplementedError, match="independent expected results"):
        load_scenario(scenarios, "functional")


def test_register_paths_and_legacy_calls_share_one_access_path():
    """Exercise the scenario API boundary, not a substitute for native bus tests."""
    import asyncio
    from unittest.mock import AsyncMock, call

    async def sequence(tb):
        pass

    tb = RuntimeTestbench(None, Scenario("csr", sequence), inputs=(), outputs=())
    tb.csr = AsyncMock(return_value=3)

    async def exercise():
        await tb.write("CTRL", 3)
        await tb.write("", "CTRL", 3)
        await tb.write("debug.CTRL", value=3, mask=1)
        await tb.write(interface="debug", register="CTRL", value=3, mask=1)
        assert await tb.read("debug.CTRL") == await tb.read("debug", "CTRL") == 3
        await tb.check("debug.CTRL", 3)
        await tb.check("debug", "CTRL", 3)
        with pytest.raises(AssertionError, match="debug.CTRL"):
            await tb.check("debug.CTRL", 2)
        for args in (("CTRL",), ("CTRL", -1), ("CTRL", 1, 2)):
            with pytest.raises(ValueError):
                await tb.write(*args)

    asyncio.run(exercise())
    assert tb.csr.await_args_list == [call("CTRL", 3, None)] * 2 + [
        call("debug.CTRL", 3, 1)] * 2 + [call("debug.CTRL")] * 5
    assert (tb.scoreboard.executed, tb.scoreboard.failed) == (3, 1)


def test_timed_register_paths_keep_physical_bank_clock():
    """Both forms schedule through the same clock and reject a wrong domain."""
    import asyncio
    from unittest.mock import AsyncMock, Mock, call

    async def sequence(tb):
        pass

    tb = RuntimeTestbench(None, Scenario("csr", sequence), inputs=(), outputs=())
    tb.register = Mock(return_value=("debug", object(), object()))
    tb.csr_clocks = {"debug": "debug_clk"}
    tb.at_cycle = AsyncMock()
    tb.csr = AsyncMock(return_value=7)

    async def exercise():
        await tb.write_at("debug_clk", 5, "debug.CTRL", 7)
        await tb.write_at("debug_clk", 5, "debug", "CTRL", 7)
        await tb.check_at("debug_clk", 6, "debug.CTRL", 7)
        await tb.check_at("debug_clk", 6, "debug", "CTRL", 7)
        with pytest.raises(ValueError, match="physical bus clock"):
            await tb.read_at("wrong_clk", 6, "debug.CTRL")

    asyncio.run(exercise())
    assert tb.at_cycle.await_args_list == [call("debug_clk", 5)] * 2 + [call("debug_clk", 6)] * 2
    assert tb.csr.await_args_list == [call("debug.CTRL", 7, None, at_edge=True)] * 2 + [
        call("debug.CTRL", at_edge=True)] * 2
    assert tb.scoreboard.passed == 2
