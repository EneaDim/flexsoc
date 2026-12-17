"""Test the authored TB lifecycle without running a simulator or faking tool results."""
from __future__ import annotations

import ast
import json
import re
import shutil
from pathlib import Path

import pytest

from flexsoc.tasks.config.config import ConfigRequest, ConfigTask
from flexsoc.tasks.dv.rtl.functional.tb import TBRequest, TBTask, TBClock
from tests.support.cli import CLIClient
from flexsoc.tasks.design.rtl.graph.graph import Graph
from flexsoc.tasks.design.rtl.graph.boundary import module_boundary
from flexsoc.tasks.core.evidence.evidence import EvidenceRequest, EvidenceTask


def scaffold(tmp_path: Path) -> Path:
    """Provide literal unit-level RTL interfaces, without pretending to run EDA."""
    run = tmp_path / "run"
    config = ConfigTask(ConfigRequest("init", run, {"name": "demo", "version": "1.0.0"}))
    config.run()
    settings = run / ".fx/settings.json"
    values = json.loads(settings.read_text())
    values["clock_domains"] = [{"name": "main", "clock": "clk_i", "reset": "rst_ni",
                                 "reset_polarity": "active_low"}]
    settings.write_text(json.dumps(values))
    ConfigTask(ConfigRequest("validate", run)).run()
    rtl = run / "design/rtl/interfaces/reg_iface/demo.sv"
    rtl.parent.mkdir(parents=True)
    rtl.write_text("module demo (\n input logic clk_i,\n input logic rst_ni,\n"
                   " input demo_reg_pkg::reg_req_t reg_req_i,\n"
                   " output demo_reg_pkg::reg_rsp_t reg_rsp_o\n);\nendmodule\n")
    package = run / "design/rtl/csr/rtl/demo_reg_pkg.sv"
    package.parent.mkdir(parents=True)
    package.write_text("""package demo_reg_pkg;
    localparam int AW = 8, DW = 32, DBW = 4;
    typedef struct packed {logic valid, write; logic [AW-1:0] addr;
        logic [DW-1:0] wdata; logic [DBW-1:0] wstrb;} reg_req_t;
    typedef struct packed {logic ready, error; logic [DW-1:0] rdata;} reg_rsp_t;
endpackage
package aux_pkg;
endpackage
""")
    regmap = run / "design/rtl/csr/py/demo_regmap.py"
    regmap.parent.mkdir(parents=True)
    regmap.write_text("PRIMARY_DOMAIN = 'main'\nREGISTERS = (Register(domain='main', name='CTRL', offset=0),)\n")
    return run


def prepare_graph(run, interface="reg_iface"):
    """Produce a real Slang closure and Graph for the literal unit design."""
    if not shutil.which("slang"):
        pytest.skip("native Slang is unavailable")
    project = run.parent
    cli = CLIClient()
    for stage in ("flist", "graph"):
        cli.execute(stage, "--run", "--ws", run, "--itf", interface,
                    "--project-root", project, "--isolated").require()
    result = Graph(run, interface, project).inspect("show")
    assert result.status == "CLEAN", result.reason
    assert result.boundary is not None, result.boundary_error
    return result


def test_setup_validate_and_read_only(tmp_path):
    """Generate three structural sources and accept only after validation."""
    run = scaffold(tmp_path)
    def task(action, *, period=None):
        """Select one operation without invoking any external producer."""
        return TBTask(TBRequest(tmp_path, run, action, "reg_iface",
                                period_ns=period)).run()
    with pytest.raises(ValueError, match="period-ns"):
        task("setup")
    prepare_graph(run)
    created = task("setup", period=10)
    assert created.status == "CREATED"
    assert created.outputs
    assert not (run / ".fx/evidence/dv/rtl/tb/reg_iface" / "cocotb" / "evidence.json").exists()
    assert {path.name for path in created.outputs} == {"demo_tb.sv", "demo_tb.py", "Makefile"}
    assert {path.name for path in created.root.iterdir()} == {"demo_tb.sv", "demo_tb.py", "Makefile"}
    assert "from support import Testbench" in (created.root / "demo_tb.py").read_text()
    preserved = task("setup", period=10)
    assert preserved.status == "PRESERVED"
    accepted = task("validate")
    assert accepted.status == "VALIDATED"
    assert accepted.evidence_state == "CLEAN"
    record = EvidenceTask(EvidenceRequest(run, "inspect", "dv/rtl/tb/reg_iface/cocotb")).run().entries[0]
    assert record.integrity == "VERIFIED" and record.freshness == "CLEAN"
    support = run / "dv/rtl/functional/support/scoreboard.py"
    assert support.relative_to(run).as_posix() in record.inputs
    support.write_text(support.read_text() + "\n# Authored support revision\n")
    assert EvidenceTask(EvidenceRequest(run, "inspect", "dv/rtl/tb/reg_iface/cocotb")).run().entries[0].freshness == "STALE"
    task("validate")
    before = {p: p.stat().st_mtime_ns for p in created.outputs}
    read = task("show")
    assert read.status == "CLEAN"
    assert before == {p: p.stat().st_mtime_ns for p in created.outputs}
    edited = created.root / "demo_tb.sv"
    edited.write_text(edited.read_text() + "\n// user edit\n")
    record = EvidenceTask(EvidenceRequest(run, "inspect", "dv/rtl/tb/reg_iface/cocotb")).run().entries[0]
    assert record.freshness == "STALE"
    task("validate")
    record = EvidenceTask(EvidenceRequest(run, "inspect", "dv/rtl/tb/reg_iface/cocotb")).run().entries[0]
    assert record.freshness == "CLEAN"


def test_cocotb_clock_periods_use_config_per_domain(tmp_path):
    """Honor independent domain periods from accepted Config, not guessed names."""
    run = scaffold(tmp_path)
    settings = run / ".fx/settings.json"
    values = json.loads(settings.read_text())
    values["clock_domains"] = [
        {"name": name, "clock": f"{name}_clk_i", "reset": f"{name}_rst_ni",
         "reset_polarity": "active_low", "period_ns": period}
        for name, period in (("cfg", 10), ("rx", 7), ("dsp", 13))
    ]
    values["csr_banks"] = {"control": {"block": "demo", "domain": "cfg", "reg2hw": "reg2hw",
                                      "hw2reg": "hw2reg", "prefix": "cfg"}}
    settings.write_text(json.dumps(values))
    ConfigTask(ConfigRequest("validate", run)).run()
    rtl = run / "design/rtl/interfaces/reg_iface/demo.sv"
    rtl.write_text("""module demo (
 input logic cfg_clk_i,
 input logic cfg_rst_ni,
 input logic rx_clk_i,
 input logic rx_rst_ni,
 input logic dsp_clk_i,
 input logic dsp_rst_ni,
 input demo_reg_pkg::reg_req_t cfg_reg_req_i,
 output demo_reg_pkg::reg_rsp_t cfg_reg_rsp_o
);
endmodule
""")
    # The logical CSR name is independent of the physical prefix and domain.
    prepare_graph(run)
    result = TBTask(TBRequest(tmp_path, run, "setup", "reg_iface")).run()
    testbench = (result.root / "demo_tb.py").read_text()
    assert "tb.add_clock(\'cfg_clk_i\', 10000, True)" in testbench
    assert "tb.add_clock(\'rx_clk_i\', 7000, True)" in testbench
    assert "tb.add_clock(\'dsp_clk_i\', 13000, True)" in testbench


def test_generated_multi_stream_driver_uses_port_contract(tmp_path):
    """Generated hold checker follows output-valid metadata, not a fixed signal."""
    run = scaffold(tmp_path)
    settings = run / ".fx/settings.json"
    values = json.loads(settings.read_text())
    values["clock_domains"] = [
        {"name": name, "clock": f"{name}_clk_i", "reset": f"{name}_rst_ni",
         "reset_polarity": "active_low", "period_ns": period}
        for name, period in (("cfg", 10), ("rx", 7), ("dsp", 13))
    ]
    values["verification_interfaces"] = {
        "source": {"clock": "rx_clk_i", "direction": "input", "valid": "rx_valid_i",
                   "ready": "rx_ready_o", "fields": {"sample": "rx_sample_i"}},
        "sink": {"clock": "dsp_clk_i", "direction": "output", "valid": "dsp_valid_o",
                 "ready": "dsp_ready_i", "fields": {"data": "dsp_result_o"}},
    }
    values["csr_banks"] = {"control": {"block": "demo", "domain": "cfg", "reg2hw": "reg2hw",
                                      "hw2reg": "hw2reg", "prefix": "cfg"}}
    settings.write_text(json.dumps(values))
    ConfigTask(ConfigRequest("validate", run)).run()
    rtl = run / "design/rtl/interfaces/reg_iface/demo.sv"
    rtl.write_text("""module demo (
 input logic cfg_clk_i,
 input logic cfg_rst_ni,
 input logic rx_clk_i,
 input logic rx_rst_ni,
 input logic dsp_clk_i,
 input logic dsp_rst_ni,
 input demo_reg_pkg::reg_req_t cfg_reg_req_i,
 output demo_reg_pkg::reg_rsp_t cfg_reg_rsp_o,
 input logic [15:0] rx_sample_i,
 input logic rx_valid_i,
 output logic rx_ready_o,
 output logic [31:0] dsp_result_o,
 output logic dsp_valid_o,
 input logic dsp_ready_i
);
endmodule
""")
    prepare_graph(run)
    result = TBTask(TBRequest(tmp_path, run, "setup", "reg_iface",
                              period_ns=10)).run()
    harness = (result.root / "demo_tb.py").read_text()
    assert "'source', direction='input'" in harness
    assert "'sink', direction='output'" in harness
    assert "StreamDriver" not in harness and "StreamMonitor" not in harness
    assert "rx_sample_i" in harness and "rx_valid_i" in harness
    call = next(n for n in ast.walk(ast.parse(harness))
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "Testbench")
    bindings = {kw.arg: ast.literal_eval(kw.value) for kw in call.keywords if kw.arg in {"inputs", "outputs"}}
    assert "dsp_ready_i" in bindings["inputs"]
    assert "dsp_result_o" not in bindings["inputs"] and "dsp_result_o" in bindings["outputs"]
    assert {path.name for path in result.root.iterdir()} == {"demo_tb.sv", "demo_tb.py", "Makefile"}


def test_public_tb_cli_setup_validate_and_show(tmp_path, monkeypatch, capsys):
    """Public CLI actions create, accept and read TB files without rewriting them."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = scaffold(tmp_path)
    from flexsoc.interfaces.cli.main import FlexSoCCLI

    cli = FlexSoCCLI()
    prepare_graph(run)
    args = ["--itf", "reg_iface", "--ws", str(run), "--project-root", str(tmp_path)]
    assert cli(["tb", "--setup", *args, "--period-ns", "10"]) == 0
    assert cli(["tb", "--validate", *args]) == 0
    output = run / "dv/rtl/functional/interfaces/reg_iface/tb/cocotb"
    files = {p: p.stat().st_mtime_ns for p in output.rglob("*") if p.is_file()}
    capsys.readouterr()
    assert cli(["tb", "--show", *args, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)
    assert files == {p: p.stat().st_mtime_ns for p in files}


@pytest.mark.parametrize("imports,parameters,expected", (
    ("", "", "module demo_tb ();"),
    ("import demo_reg_pkg::*;", "", "module demo_tb import demo_reg_pkg::*; ();"),
    ("import demo_reg_pkg::*; import aux_pkg::*;", "",
     "module demo_tb import demo_reg_pkg::*; import aux_pkg::*; ();"),
    ("import demo_reg_pkg::*;", "#(parameter int WIDTH = 16)",
     "module demo_tb import demo_reg_pkg::*; #( parameter int WIDTH = 16 ) ();"),
))
def test_generated_wrapper_module_header(tmp_path, imports, parameters, expected):
    """Preserve package imports and terminate an explicit empty TB port list."""
    run = scaffold(tmp_path)
    rtl = run / "design/rtl/interfaces/reg_iface/demo.sv"
    original = rtl.read_text()
    rtl.write_text(original.replace("module demo (", f"module demo {imports} {parameters} (", 1))
    prepare_graph(run)
    result = TBTask(TBRequest(tmp_path, run, "setup", "reg_iface", period_ns=10)).run()
    wrapper = (result.root / "demo_tb.sv").read_text()
    header = wrapper.split("module demo_tb", 1)[1].split("();", 1)[0]
    assert " ".join(("module demo_tb" + header + "();").split()) == expected
    assert "\t" not in wrapper
    assert all((len(line) - len(line.lstrip())) % 4 == 0 for line in wrapper.splitlines())
    for number in range(1, 8):
        assert f"// {number}." in wrapper
    if parameters:
        assert ".WIDTH(WIDTH)" in wrapper


def test_axi_lite_cocotb_declarations_use_package_types():
    """AXI-Lite typedef package exposes data types, not AW/DW/DBW constants."""
    from flexsoc.tasks.dv.rtl.functional.tb import TBWindow
    from flexsoc.templates.engine import templates

    window = TBWindow("main", "main", "axi_lite_i", "axi_lite_o",
                      "demo_axi_lite_pkg::axi_lite_req_t",
                      "demo_axi_lite_pkg::axi_lite_rsp_t")
    rendered = templates.render(
        "dv/rtl/functional/tb/cocotb/tb.sv.j2", top="demo", interface="axi_lite",
        windows=[window], imports=(), parameters="", parameter_names=(),
        clock_decls="", input_decls="", output_decls="", other_decls="", dut_pins="", default_package="demo_reg_pkg",
    )
    assert "demo_axi_lite_pkg::addr_t main_axi_awaddr" in rendered
    assert "demo_axi_lite_pkg::data_t main_axi_wdata" in rendered
    assert "demo_axi_lite_pkg::strb_t main_axi_wstrb" in rendered
    assert "::AW" not in rendered
    assert "::DW" not in rendered
    assert "::DBW" not in rendered


def test_tb_help_separates_structure_and_simulation():
    """Waveform and producer operations belong exclusively to RTL Tests."""
    from click.testing import CliRunner
    from flexsoc.interfaces.cli.dv.rtl.functional.tb import TBCLI
    from flexsoc.interfaces.cli.dv.rtl.functional.command import command
    runner = CliRunner()
    tb = runner.invoke(TBCLI.command, ["-h"])
    rtest = runner.invoke(command, ["-h"])
    assert tb.exit_code == rtest.exit_code == 0
    for option in ("--wave", "--viewer", "--test", "--coverage"):
        assert option not in tb.output
        assert option in rtest.output
    assert "Graph" in tb.output and "Slang" in tb.output
    assert "--run" not in [line.strip().split()[0] for line in tb.output.splitlines() if line.strip().startswith("--")]
    assert "--setup" in tb.output and "Graph" in tb.output
    assert "--run" in rtest.output


def test_rtest_help_explains_authored_and_generated_files():
    """Describe the authored Python scenarios and the per-scenario outputs."""
    from click.testing import CliRunner
    from flexsoc.interfaces.cli.dv.rtl.functional.command import command

    result = CliRunner().invoke(command, ["-h"])
    assert result.exit_code == 0
    for label in ("scenarios/<test>.py", "--interfaces", "--test"):
        assert label in result.output


def test_generated_cocotb_requires_actual_output_checks(tmp_path):
    """A successful simulator exit with no checks must not become PASS."""
    run = scaffold(tmp_path)
    prepare_graph(run)
    created = TBTask(TBRequest(tmp_path, run, "setup", "reg_iface",
                               period_ns=10)).run()
    harness = (created.root / "demo_tb.py").read_text()
    assert "await ScenarioRunner().run(dut, build_tb)" in harness
    assert "from support import Testbench" in harness
    assert ".vec" not in harness


def test_scenario_checks_explicit_capabilities():
    """An authored scenario uses declared bindings, not a port-name convention."""
    from flexsoc.tasks.dv.rtl.functional.tests import Scenario

    async def sequence(ctx):
        """Native scenario coroutine."""
        await ctx.drive('transport', data=1)
    case = Scenario('smoke', sequence, inputs={'source': ({'data': 1},)})
    case.validate(clocks={'transport'}, interfaces={'source': {'direction': 'input', 'clock': 'transport', 'fields': {'data': 'data'}}})
    with pytest.raises(ValueError, match='capabilities'):
        case.validate(interfaces={'source': {'direction': 'output', 'clock': 'transport', 'fields': {'data': 'data'}}})


@pytest.mark.parametrize("interface", ("reg_iface", "tlul", "axi_lite", "axi"))
def test_generic_tb_uses_native_symbolic_boundary(tmp_path, interface):
    """Create a generic IP/SoC harness with arbitrary names and no implicit bus."""
    run = scaffold(tmp_path)
    settings = run / ".fx/settings.json"
    values = json.loads(settings.read_text())
    values.update(kind="soc" if interface == "axi" else "ip", csr_banks={}, clock_domains=[
        {"name": "transport", "clock": "oscillator", "reset": "clear", "reset_polarity": "active_high", "period_ns": 8},
        {"name": "processing", "clock": "timing", "period_ns": 12}])
    settings.write_text(json.dumps(values))
    ConfigTask(ConfigRequest("validate", run)).run()
    rtl = run / "design/rtl/interfaces" / interface / "demo.sv"
    rtl.parent.mkdir(parents=True, exist_ok=True)
    rtl.write_text("""module demo #(parameter int Width = 8) (
    input oscillator, clear, timing,
    input signed [Width-1:0] sample, other,
    input logic [Width-1:0] values [2],
    output logic [Width-1:0] result,
    output logic forwarded,
    inout pad
);
    always_ff @(posedge oscillator or posedge clear)
        if (clear) result <= '0; else result <= sample + other;
    logic state;
    always_ff @(posedge timing) state <= ~state;
    assign forwarded = oscillator;
endmodule
""")
    graph = prepare_graph(run, interface)
    assert {p["name"] for p in graph.ports} == {"oscillator", "clear", "timing", "sample", "other", "values", "result", "forwarded", "pad"}
    roles = {p["name"]: p["role"] for p in graph.ports}
    assert roles["oscillator"] == roles["timing"] == "clock-candidate"
    assert roles["clear"] == "reset-candidate"
    assert roles["forwarded"] == "forwarded-clock"
    assert graph.boundary["parameter_names"] == ["Width"]
    command = graph.log.read_text().splitlines()[0]
    assert "--ast-json " in command and "--cst-json " in command
    assert not list(graph.index.parent.glob("*cst*"))
    saved = {path: path.stat().st_mtime_ns for path in (graph.index, graph.ast, graph.log)}
    result = TBTask(TBRequest(tmp_path, run, "setup", interface)).run()
    wrapper = (result.root / "demo_tb.sv").read_text()
    harness = (result.root / "demo_tb.py").read_text()
    assert all(f"({p['name']})" in wrapper for p in graph.ports)
    assert "Width-1:0" in wrapper.replace(" ", "") and ".Width(Width)" in wrapper
    assert "values[2]" in wrapper.replace(" ", "")
    assert "wire logic pad;" in wrapper
    assert "tb.add_clock('oscillator', 8000, True)" in harness
    assert "tb.add_clock('timing', 12000, True)" in harness
    assert "tb.add_reset('transport', 'oscillator', 'clear', False)" in harness
    assert "tb.add_reset('processing'" not in harness
    assert "tb.add_clock('forwarded'" not in harness
    assert TBTask(TBRequest(tmp_path, run, "validate", interface)).run().status == "VALIDATED"
    assert saved == {path: path.stat().st_mtime_ns for path in saved}


def test_setup_requires_current_graph_and_preserves_authored_tb(tmp_path):
    """A missing structural producer cannot be replaced by source-text parsing."""
    run = scaffold(tmp_path)
    task = TBTask(TBRequest(tmp_path, run, "setup", "reg_iface", period_ns=10))
    with pytest.raises(ValueError, match="requires a current Graph"):
        task.run()
    assert not task.target.exists()
    task.target.mkdir(parents=True)
    for path in task.sources():
        path.write_text("authored content\n")
    assert task.run().status == "PRESERVED"
    assert all(path.read_text() == "authored content\n" for path in task.sources())
    (task.target / "demo_tb.py").write_text("def build_tb(dut, scenario):\n    pass\n")
    with pytest.raises(ValueError, match="requires a current RTL filelist"):
        TBTask(TBRequest(tmp_path, run, "validate", "reg_iface")).run()


def test_symbolic_cst_boundary_and_pure_render(tmp_path):
    """Unit-level native syntax shape checks without claiming an EDA execution."""
    def token(text):
        """Represent one CST token in the literal fixture."""
        return {"text": text}

    def port(name, direction="", datatype="", dimensions=""):
        """Represent one ANSI declarator with optional inherited header."""
        return {"kind": "ImplicitAnsiPort", "header": {"direction": token(direction),
                "dataType": {**token(datatype), "kind": "ImplicitType" if datatype.startswith("signed ") else "LogicType"}}, "declarator": {"name": token(name),
                "dimensions": token(dimensions)}}

    raw = [("pulse", "In", "logic"), ("clear", "In", "logic"), ("word", "In", "logic signed[7:0]"),
           ("other", "In", "logic signed[7:0]"), ("array", "Out", "logic[7:0]$[2]"),
           ("pad", "InOut", "logic")]
    cst = {"syntaxTrees": [{"root": {"kind": "CompilationUnit", "members": [{"kind": "ModuleDeclaration", "header": {
        "name": token("demo"), "ports": {"kind": "AnsiPortList", "ports": [
            port("pulse", "input "), port("clear"), port("word", "input ", "signed [Width-1:0]"),
            port("other"), port("array", "output ", "logic [Width-1:0]", "[2]"), port("pad", "inout ")]},
        "parameters": {"declarations": [{"kind": "ParameterDeclaration", "keyword": token("parameter "),
            "type": token("int "), "declarators": [{"name": token("Width"), "initializer": token(" = 8")}]}]}}}]}}]}
    boundary = module_boundary(cst, "demo", [dict(name=name, direction=direction, type=datatype) for name, direction, datatype in raw])
    ports = []
    for name, direction, _ in raw:
        ports.append({"name": name, "direction": {"In": "input", "Out": "output", "InOut": "inout"}[direction],
                      "role": {"pulse": "clock-candidate", "clear": "reset-candidate"}.get(name, "data"), **boundary["ports"][name]})
    assert boundary["ports"]["pulse"]["datatype"] == boundary["ports"]["clear"]["datatype"] == "logic"
    assert boundary["ports"]["word"]["datatype"] == boundary["ports"]["other"]["datatype"] == "logic signed [Width-1:0]"
    assert boundary["ports"]["array"]["dimensions"] == "[2]"
    task = TBTask(TBRequest(tmp_path, scaffold(tmp_path), "setup", "reg_iface", period_ns=10))
    task.values["csr_banks"] = {}
    files = task.render("demo", (TBClock("domain", "pulse", "clear", "high", 10),),
                        "reg_iface", tuple(ports), boundary, task.target)
    sv = files[task.target / "demo_tb.sv"]
    py = files[task.target / "demo_tb.py"]
    assert ".Width(Width)" in sv and "array[2];" in sv and "wire logic pad;" in sv
    assert "tb.add_clock('pulse', 10000, True)" in py
    assert "tb.add_reset('domain', 'pulse', 'clear', False)" in py
    ast.parse(py)
    cst["syntaxTrees"][0]["root"]["members"][0]["header"]["ports"]["ports"][0]["kind"] = "ExplicitAnsiPort"
    with pytest.raises(ValueError, match="unsupported explicit"):
        module_boundary(cst, "demo", [dict(name=name, direction=direction, type=datatype) for name, direction, datatype in raw])


def test_activity_metrics_use_only_observed_simulator_markers():
    """Read actual activity markers without inferring verification from vector file sizes."""
    from flexsoc.tasks.dv.rtl.functional.simulator import Simulator
    task = Simulator
    assert task.execution_counts("simulator finished with exit code 0") == (None, None, None, None)
    log = ("[TB][INPUTS] applied=7\n[TB][TRANSACTIONS] completed=2\n"
           "[TB][CHECKS] executed=4 failed=0\n")
    assert task.execution_counts(log) == (7, 4, 0, 2)
    native = "[TB][INPUTS] applied=5\n[TB][CHECKS] executed=3 failed=1\n"
    assert task.execution_counts(native) == (5, 3, 1, None)


def test_stream_tb_is_protocol_neutral(tmp_path):
    """Generated driver and monitor have no inferred ready/valid signal names."""
    run = scaffold(tmp_path)
    rtl = run / 'design/rtl/interfaces/reg_iface/demo.sv'
    rtl.write_text('module demo (\n input logic clk_i,\n input logic rst_ni,\n'
                   ' input demo_reg_pkg::reg_req_t reg_req_i,\n'
                   ' output demo_reg_pkg::reg_rsp_t reg_rsp_o,\n'
                   ' input logic mystery_i,\n output logic mystery_o\n);\nendmodule\n')
    prepare_graph(run)
    result = TBTask(TBRequest(tmp_path, run, 'setup', 'reg_iface',
                              period_ns=10)).run()
    harness = (result.root / 'demo_tb.py').read_text()
    assert "mystery_i" in harness
    call = next(n for n in ast.walk(ast.parse(harness))
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "Testbench")
    bindings = {kw.arg: ast.literal_eval(kw.value) for kw in call.keywords if kw.arg in {"inputs", "outputs"}}
    assert "mystery_o" not in bindings["inputs"] and "mystery_o" in bindings["outputs"]
    assert len(tuple(result.root.iterdir())) == 3


def test_tb_clock_domains_can_share_reset_and_omit_reset(tmp_path):
    """Render a real Cocotb harness with three clocks and one physical reset."""
    run = scaffold(tmp_path)
    settings = run / ".fx/settings.json"
    values = json.loads(settings.read_text())
    values["clock_domains"] = [
        {"name": "a", "clock": "a_clk_i", "reset": "shared_rst_ni",
         "reset_polarity": "active_low", "period_ns": 7},
        {"name": "b", "clock": "b_clk_i", "reset": "shared_rst_ni",
         "reset_polarity": "active_low", "period_ns": 11},
        {"name": "c", "clock": "c_clk_i", "period_ns": 13},
    ]
    values["csr_banks"] = {"control": {"block": "demo", "domain": "a", "reg2hw": "reg2hw",
                                      "hw2reg": "hw2reg", "prefix": "a"}}
    settings.write_text(json.dumps(values))
    ConfigTask(ConfigRequest("validate", run)).run()
    rtl = run / "design/rtl/interfaces/reg_iface/demo.sv"
    rtl.write_text("""module demo (
 input logic a_clk_i,
 input logic b_clk_i,
 input logic c_clk_i,
 input logic shared_rst_ni,
 input demo_reg_pkg::reg_req_t a_reg_req_i,
 output demo_reg_pkg::reg_rsp_t a_reg_rsp_o
);
endmodule
""")
    prepare_graph(run)
    result = TBTask(TBRequest(tmp_path, run, "setup", "reg_iface",
                              period_ns=10)).run()
    tb = (result.root / "demo_tb.py").read_text()
    for signal, period in (("a_clk_i", 7), ("b_clk_i", 11), ("c_clk_i", 13)):
        assert f"tb.add_clock({signal!r}, {period * 1000}, True)" in tb
    assert "tb.add_reset('a', 'a_clk_i', 'shared_rst_ni', True)" in tb
    assert "tb.add_reset('b', 'b_clk_i', 'shared_rst_ni', True)" in tb
    assert "tb.add_reset('c'" not in tb


def test_tb_setup_requires_no_authored_scenario(tmp_path):
    """Generate the TB from RTL/Config/CSR with no vector artefact producer."""
    run = scaffold(tmp_path)
    scenarios = run / "dv/rtl/functional/scenarios"
    prepare_graph(run)
    result = TBTask(TBRequest(tmp_path, run, "setup", "reg_iface",
                              period_ns=10)).run()
    assert not (result.root / "demo_regmap.py").exists()
    assert not scenarios.exists()


def test_tb_setup_does_not_require_register_map(tmp_path):
    """The structural stage has no Python CSR dependency."""
    run = scaffold(tmp_path)
    (run / "design/rtl/csr/py/demo_regmap.py").unlink()
    request = TBRequest(tmp_path, run, "setup", "reg_iface", period_ns=10)
    prepare_graph(run)
    result = TBTask(request).run()
    assert len(result.outputs) == 3
    assert TBTask(TBRequest(tmp_path, run, "validate", "reg_iface")).run().status == "VALIDATED"


def test_tlul_wrapper_uses_vendor_fields_and_integrity():
    """Check the structural binding without pretending to elaborate or simulate it."""
    from flexsoc.tasks.dv.rtl.functional.tb import TBWindow
    from flexsoc.templates.engine import templates
    window = TBWindow("main", "main", "tl_i", "tl_o", "tlul_pkg::tl_h2d_t", "tlul_pkg::tl_d2h_t")
    wrapper = templates.render("dv/rtl/functional/tb/cocotb/tb.sv.j2", top="demo",
        interface="tlul", windows=[window], imports=(), parameters="", parameter_names=(),
        clock_decls="", input_decls="", output_decls="", other_decls="", dut_pins="", default_package="demo_reg_pkg")
    assert "tlul_pkg::tl_h2d_t tl_i;" in wrapper
    assert "tlul_pkg::get_cmd_intg(tl_i)" in wrapper
    assert "tlul_pkg::get_data_intg(tl_i.a_data)" in wrapper
    assert "tl_o.d_source" in wrapper and "tl_o.d_opcode" in wrapper
    assert "108:0" not in wrapper and "65:0" not in wrapper


def test_authored_tb_helpers_are_tracked(tmp_path):
    """New helper data invalidates acceptance; native build folders do not."""
    run = scaffold(tmp_path)
    prepare_graph(run)
    result = TBTask(TBRequest(tmp_path, run, "setup", "reg_iface", period_ns=10)).run()
    task = TBTask(TBRequest(tmp_path, run, "validate", "reg_iface"))
    task.run()
    stage = "dv/rtl/tb/reg_iface/cocotb"
    def freshness():
        """Read the actual accepted TB Evidence."""
        return EvidenceTask(EvidenceRequest(run, "inspect", stage)).run().entries[0].freshness
    helper = result.root / "helpers" / "vectors.bin"
    helper.parent.mkdir()
    helper.write_bytes(b"abc")
    assert freshness() == "STALE"
    task.run()
    assert freshness() == "CLEAN"
    build = result.root / "sim_build"
    build.mkdir()
    (build / "object").write_bytes(b"generated")
    assert freshness() == "CLEAN"
    helper.write_bytes(b"changed")
    assert freshness() == "STALE"


@pytest.mark.parametrize("clocked", [False, True], ids=["clockless", "resetless"])
def test_direct_pin_groups_preserve_named_dut_connections(tmp_path, clocked):
    """Render raw-pin groups without replacing the complete DUT connection list."""
    run = scaffold(tmp_path)
    task = TBTask(TBRequest(tmp_path, run, "setup", "reg_iface"))
    task.values["csr_banks"] = {}
    groups = {"operands": {"direction": "input", "fields": {"a": "a_i", "b": "b_i"}},
              "result": {"direction": "output", "fields": {"y": "y_o"}}}
    clocks = ()
    raw_ports = [("a_i", "input", "logic[7:0]"), ("b_i", "input", "logic[7:0]"),
                 ("y_o", "output", "logic[7:0]")]
    if clocked:
        raw_ports.insert(0, ("clk_i", "input", "logic"))
        clocks = (TBClock("main", "clk_i", None, None, 10),)
        for group in groups.values():
            group["clock"] = "clk_i"
    task.values["verification_interfaces"] = groups
    ports = tuple({"name": name, "direction": direction, "role": "data", "datatype": datatype,
                   "dimensions": "", "resolved_type": datatype}
                  for name, direction, datatype in raw_ports)
    boundary = {"parameters": "parameter int WIDTH = 8" if clocked else "",
                "parameter_names": ("WIDTH",) if clocked else (), "imports": ()}
    files = task.render("demo", clocks, "direct", ports, boundary, task.target)
    sv = files[task.target / "demo_tb.sv"]
    py = files[task.target / "demo_tb.py"]
    connection_block = sv.split("u_dut (", 1)[1].split(");", 1)[0]
    connections = re.findall(r"\.(\w+)\s*\(\s*(\w+)\s*\)", connection_block)
    assert connections == [(name, name) for name, _, _ in raw_ports]
    assert len(re.findall(r",", connection_block)) == len(raw_ports) - 1
    assert "{" not in connection_block
    assert "tb.add_pins('operands'" in py and "tb.add_pins('result'" in py
    if clocked:
        assert ".WIDTH(WIDTH)" in sv
        assert "tb.add_clock('clk_i', 10000, True)" in py
    ast.parse(py)
