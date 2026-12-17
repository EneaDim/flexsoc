"""Exercise the same authored module and vectors through public stages."""

import importlib.util
import json
from pathlib import Path
import shutil

import pytest

from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.dv.rtl.functional.scenario import load_verified_vectors
from tests.support.cli import CLIClient


@pytest.fixture
def direct_workspace(tmp_path, request):
    """Prepare real authored Model, Model Test and RTL scenario without a bus."""
    run = tmp_path / "sat8"
    client = CLIClient()

    def execute(*args):
        """Invoke one existing public stage, retaining its original diagnostics."""
        return client.execute(*args, "--ws", run, "--isolated").require()

    execute("config", "--init", "--name", "sat8")
    path = run / ".fx/settings.json"
    config = json.loads(path.read_text())
    config.update(rtl_core={"file": "arithmetic/sat8.sv", "module": "sat8"},
                  csr_banks={}, clock_domains=[],
                  functional_ports={pin: {"direction": direction, "width": 8}
                                    for pin, direction in (("a_i", "input"), ("b_i", "input"), ("y_o", "output"))},
                  verification_interfaces={
                      "operands": {"direction": "input", "fields": {"a": "a_i", "b": "b_i"}},
                      "result": {"direction": "output", "fields": {"y": "y_o"}}},
                  sdc_defaults={"clock_period_ns": 100, "input_delay_ns": 1, "output_delay_ns": 1})
    clocked = getattr(request, "param", False)
    if clocked:
        config["clock_domains"] = [{"name": "main", "clock": "clk_i", "period_ns": 10}]
        for binding in config["verification_interfaces"].values():
            binding["clock"] = "clk_i"
    path.write_text(json.dumps(config))
    execute("config", "--validate")
    execute("model", "--setup", "--lang", "python")
    (run / "design/model/sat8.py").write_text('''def saturate(a, b):
    """Return the unsigned eight-bit saturated sum."""
    return min(a + b, 255)
''')
    execute("model", "--validate")
    execute("mtest", "--setup", "--lang", "python")
    (run / "dv/model/sat8_model_tests.py").write_text('''import json
import os
from pathlib import Path
from sat8 import saturate


def test_basic():
    # Independent known answers, then export the checked data.
    inputs = [{"a": 2, "b": 3}, {"a": 250, "b": 15}]
    expected = [{"y": 5}, {"y": 255}]
    assert [{"y": saturate(**record)} for record in inputs] == expected
    fmt = {"width": 8, "signed": False}
    data = {"schema": 1, "case": "test_basic", "seed": 1, "configuration": {},
            "inputs": {"operands": {"fields": {"a": fmt, "b": fmt}, "records": inputs}},
            "expected": {"result": {"fields": {"y": fmt}, "records": expected}}}
    path = Path(os.environ["FLEXSOC_MODEL_ARTIFACTS"]) / "vectors/test_basic-1.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
''')
    execute("mtest", "--validate")
    execute("mtest", "--run")
    assert load_verified_vectors(run, "test_basic", 1).data["expected"]["result"]["records"] == [{"y": 5}, {"y": 255}]
    execute("rtl", "--setup")
    core = run / "design/rtl/core/arithmetic/sat8.sv"
    core.write_text('''module sat8(input logic [7:0] a_i, b_i, output logic [7:0] y_o);
    wire [8:0] sum = {1'b0, a_i} + {1'b0, b_i};
    assign y_o = sum[8] ? 8'hff : sum[7:0];
endmodule
''')
    if clocked:
        core.write_text("""module sat8 #(parameter WIDTH = 8)(input logic clk_i,
    input logic [WIDTH-1:0] a_i, b_i, output logic [WIDTH-1:0] y_o);
    wire [WIDTH:0] sum = {1'b0, a_i} + {1'b0, b_i};
    always_ff @(posedge clk_i) y_o <= sum[WIDTH] ? {WIDTH{1'b1}} : sum[WIDTH-1:0];
endmodule
""")
    execute("rtl", "--validate")
    execute("rtest", "--setup", "--itf", "direct")
    scenarios = run / "dv/rtl/functional/scenarios"
    (scenarios / "functional.py").unlink()
    (scenarios / "test_basic.py").write_text('''from pathlib import Path
from support import Scenario, StreamExpectation
from support.export import read_vectors, wire_records


async def sequence(tb):
    for record in tb.inputs["operands"]:
        await tb.drive_pins("operands", record)
        await tb.sample_pins("result", settle_ps=1000)


def build(seed=1):
    run = Path(__file__).resolve().parents[4]
    vector = read_vectors(run, "test_basic", seed)
    return Scenario("test_basic", sequence, seed=seed, model_vector=vector,
                    inputs={"operands": wire_records(vector.data["inputs"]["operands"])},
                    expected={"result": (StreamExpectation.from_vector(vector.data["expected"]["result"]),)})
''')
    if clocked:
        scenario = scenarios / "test_basic.py"
        scenario.write_text(scenario.read_text().replace(', settle_ps=1000', ''))
    execute("rtest", "--validate", "--itf", "direct")
    return run, execute


@pytest.mark.parametrize("direct_workspace", [False, True], indirect=True, ids=["clockless", "clocked"])
def test_direct_model_export_and_scenario_acceptance(direct_workspace):
    """Real Model execution and vector provenance do not need Slang or a simulator."""
    run, execute = direct_workspace
    stage = EvidenceStore(run).inspect_one("dv/rtl/functional/scenario/test_basic")
    assert (stage.state, stage.freshness, stage.integrity) == ("ACCEPTED", "CLEAN", "VERIFIED")
    assert "dv/model/results/python/vectors/test_basic-1.json" in stage.inputs
    assert not (run / "design/rtl/interfaces/direct/sat8.sv").exists()
    assert not (run / "design/rtl/csr").exists()
    execute("flist", "--setup", "--itf", "direct")
    execute("syn", "--setup", "--itf", "direct")
    execute("syn", "--validate", "--itf", "direct")
    assert not (run / "impl").exists()


def require_native(*tools):
    """Skip explicitly when the selected native engines cannot be executed."""
    missing = [tool for tool in tools if not shutil.which(tool)]
    if importlib.util.find_spec("cocotb") is None:
        missing.append("cocotb")
    if missing:
        pytest.skip("direct module prerequisites unavailable: " + ", ".join(missing))


def structural_and_tb(run, execute, *, clocked=False):
    """Exercise the actual Slang closure, Graph, constraints and Cocotb TB."""
    scope = ("--itf", "direct")
    for stage, action in (("flist", "--run"), ("graph", "--run"), ("graph", "--validate"),
                          ("sdc", "--run"), ("sdc", "--validate")):
        execute(stage, action, *scope)
    sdc = run / "design/rtl/interfaces/direct/sdc/sat8.sdc"
    if clocked:
        assert "get_ports {clk_i}" in sdc.read_text()
    else:
        assert "create_clock -name {virtual_io} -period 100" in sdc.read_text()
    for stage in ("cdc", "rdc", "dft"):
        execute(stage, "--run", *scope, "--sdc", sdc)
        execute(stage, "--validate", *scope)
    execute("lint", "--run", *scope, "--tool", "slang")
    execute("tb", "--setup", *scope)
    execute("tb", "--validate", *scope)
    execute("rtest", "--run", *scope, "--test", "test_basic")
    result = run / "dv/rtl/functional/interfaces/direct/results/test_basic"
    assert json.loads((result / "run.json").read_text())["status"] == "PASS"
    assert (result / "actual/result.vec").read_text().splitlines() == ["05", "ff"]
    assert (result / "applied/operands.jsonl").is_file()
    assert not (result / "accepted").exists()


@pytest.mark.eda
def test_native_direct_module_rtl(direct_workspace):
    """Check real functional output and prove a wrong DUT cannot pass the oracle."""
    require_native("slang", "verilator", "cocotb-config", "make")
    run, execute = direct_workspace
    structural_and_tb(run, execute)
    core = run / "design/rtl/core/arithmetic/sat8.sv"
    core.write_text(core.read_text().replace("8'hff", "8'hfe"))
    execute("rtl", "--validate")
    execute("flist", "--run", "--itf", "direct", "--force")
    execute("graph", "--run", "--itf", "direct", "--force")
    execute("tb", "--validate", "--itf", "direct")
    result = CLIClient().execute("rtest", "--run", "--itf", "direct", "--test", "test_basic", "--ws", run, "--isolated")
    assert result.exit_code != 0
    record = run / "dv/rtl/functional/interfaces/direct/results/test_basic/run.json"
    assert json.loads(record.read_text())["status"] == "FAIL"


@pytest.mark.eda
@pytest.mark.parametrize("direct_workspace", [True], indirect=True)
def test_native_direct_clocked_resetless_module(direct_workspace):
    """Use a parameterized resetless stage with a real clock and the same vectors."""
    require_native("slang", "verilator", "cocotb-config", "make")
    structural_and_tb(*direct_workspace, clocked=True)


@pytest.mark.eda
def test_native_direct_module_post_syn(direct_workspace):
    """Use actual logical mapping and mapped VCD, without physical implementation."""
    require_native("slang", "verilator", "cocotb-config", "make", "yosys", "sta")
    run, execute = direct_workspace
    structural_and_tb(run, execute)
    execute("pdk", "--setup", "--name", "nangate45")
    execute("pdk", "--validate")
    for stage in ("syn", "sta", "power_estimate", "gls", "power_analysis"):
        scope = ("--itf", "direct")
        if stage != "syn":
            scope += ("--stage", "post_syn")
        if stage in ("gls", "power_analysis"):
            scope += ("--test", "test_basic")
        for action in ("--setup", "--validate", "--run"):
            execute(stage, action, *scope)
        result = execute(stage, "--show", *scope, "--json").json()
        assert (result["freshness"], result["integrity"]) == ("CLEAN", "VERIFIED")
        assert result["status"] == ("PASS" if stage in ("sta", "gls") else "GENERATED"), result
        if stage == "power_analysis":
            assert result["details"]["annotated_pins"] > 0
            assert result["details"]["total_w"] >= 0
    assert not (run / "impl").exists()
