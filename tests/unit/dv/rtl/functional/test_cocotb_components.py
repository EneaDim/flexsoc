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
        resets=[], csr_bindings=[], driver_class="RegIfaceDriver", bindings=[], inputs="()", outputs="()")
    ast.parse(source)
    assert "from flexsoc.tasks.dv.rtl.functional.tests import Testbench" in source
    assert "await ScenarioRunner().run(dut, build_tb)" in source
    assert "drivers." not in source and ".vec" not in source


def test_measurement_checks_bounds_and_actual_failure():
    """Use the real runtime scoreboard with artifact recording disabled."""
    async def sequence(ctx):
        pass

    scoreboard = Scoreboard()
    tb = RuntimeTestbench(None, Scenario("measurement", sequence), inputs=(),
                          outputs=(), scoreboard=scoreboard)
    tb.artifacts = RunArtifacts(None, tb)
    ctx = RuntimeTestContext(tb)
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
