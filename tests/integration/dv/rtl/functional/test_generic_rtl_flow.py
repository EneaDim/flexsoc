"""Exercise generic hardware metadata using real RegGen, Slang and simulation."""
from __future__ import annotations
from tests.support.paths import REPOSITORY as TEST_REPOSITORY

import importlib.util
import json
import shutil

import pytest

from flexsoc.interfaces.cli.main import FlexSoCCLI


@pytest.mark.integration
@pytest.mark.parametrize("interface,with_csr", [("reg_iface", True), ("tlul", True),
                                                ("axi_lite", True), ("reg_iface", False)])
def test_generic_bank_and_clock_binding(tmp_path, monkeypatch, capsys, interface, with_csr):
    """Elaborate arbitrary bank names and domains, then check accepted traffic."""
    tools = ["slang", "verilator", "cocotb-config"]
    modules = ["cocotb", "cocotbext"]
    if with_csr:
        modules += ["hjson", "mako", "mistletoe"]
    missing = [name for name in tools if not shutil.which(name)]
    missing += [name for name in modules if importlib.util.find_spec(name) is None]
    if missing:
        pytest.skip("real prerequisites unavailable: " + ", ".join(missing))
    repository = TEST_REPOSITORY
    if with_csr and not (repository / "vendor/opentitan_reggen/util/regtool.py").is_file():
        pytest.skip("vendored RegGen unavailable")
    monkeypatch.chdir(repository)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()

    def execute(*args):
        """Retain diagnostics from actual public CLI execution."""
        assert cli([str(arg) for arg in args]) == 0, args
        capsys.readouterr()

    execute("config", "--init", "--ws", run, "--name", "widget")
    settings = run / ".fx/settings.json"
    values = json.loads(settings.read_text())
    domains = [{"name": name, "clock": clock, "reset": "clear_i",
                "reset_polarity": "active_high", "period_ns": period}
               for name, clock, period in (("compute", "fast_i", 10), ("management", "slow_i", 14))]
    banks = {name: {"block": f"widget_{name}", "domain": domain,
                    "reg2hw": f"from_{name}", "hw2reg": f"to_{name}", "prefix": prefix}
             for name, domain, prefix in (("control", "management", "host"),
                                          ("limits", "management", "window"),
                                          ("statistics", "compute", "telemetry"))} if with_csr else {}
    values.update(rtl_core={"file": "logic/entry.sv", "module": "compute_engine"},
                  clock_domains=domains, csr_banks=banks, verification_interfaces={
        "stimulus": {"clock": "fast_i", "direction": "input", "valid": "request_i", "fields": {"word": "word_i"}},
        "result": {"clock": "fast_i", "direction": "output", "valid": "response_o", "fields": {"word": "word_o"}},
    })
    settings.write_text(json.dumps(values))
    execute("config", "--validate")
    if with_csr:
        execute("csr", "--setup")
        for bank in banks.values():
            path = run / f"design/rtl/csr/{bank['block']}.hjson"
            source = path.read_text().replace("registers: []", '''registers: [
              {name: "VALUE", desc: "Software value", swaccess: "rw", hwaccess: "hro",
               fields: [{bits: "31:0", name: "VALUE", desc: "Data"}]},
              {name: "STATUS", desc: "Hardware status", swaccess: "ro", hwaccess: "hrw", hwext: "true",
               fields: [{bits: "31:0", name: "VALUE", desc: "Data"}]}
            ]''')
            path.write_text(source)
        execute("csr", "--validate")
        execute("csr", "--rtl")
        execute("csr", "--py")
    core = run / "design/rtl/core/logic/entry.sv"
    core.parent.mkdir(parents=True)
    ports = ["input logic fast_i", "input logic slow_i", "input logic clear_i",
             "input logic request_i", "input logic [31:0] word_i", "output logic response_o",
             "output logic [31:0] word_o"]
    connections = []
    for bank in banks.values():
        block = bank["block"]
        ports += [f"input {block}_reg_pkg::{block}_reg2hw_t {bank['reg2hw']}",
                  f"output {block}_reg_pkg::{block}_hw2reg_t {bank['hw2reg']}"]
        connections.append(f"assign {bank['hw2reg']} = '0;")
    # Use both input clocks, with a shared active-high reset.
    core.write_text("module compute_engine (\n" + ",\n".join(ports) + ");\n" + "\n".join(connections) + "\n"
                    "logic tick;\nalways_ff @(posedge slow_i or posedge clear_i)\n"
                    "if (clear_i) tick <= 0; else tick <= ~tick;\n"
                    "always_ff @(posedge fast_i or posedge clear_i) begin\n"
                    "if (clear_i) begin response_o <= 0; word_o <= 0; end\n"
                    "else begin response_o <= request_i; if (request_i) word_o <= word_i; end\n"
                    "end\nendmodule\n")
    for args in (("rtl", "--validate"), ("rtl", "--top", "--itf", interface),
                 ("flist", "--run", "--itf", interface), ("graph", "--run", "--itf", interface),
                 ("tb", "--setup", "--itf", interface, "--period-ns", "10"),
                 ("tb", "--validate", "--itf", interface), ("rtest", "--setup")):
        execute(*args)
    scenario = run / "dv/rtl/functional/scenarios/functional.py"
    scenario.write_text('from support import Register, Scenario, StreamExpectation\n'
                        'async def sequence(tb):\n'
                        f'    banks = {tuple(banks)!r}\n'
                        '    for index, bank in enumerate(banks):\n'
                        '        reg = tb.regmap.domain(bank).VALUE\n'
                        '        value = reg(VALUE=index + 10)\n'
                        '        await tb.write(reg.path, value)\n'
                        '        await tb.poll(reg.path, value)\n'
                        '        await tb.check(bank, "VALUE", value)\n'
                        '    await tb.send("stimulus")\n'
                        '    await tb.wait_checked("result")\n'
                        'def build(seed=1):\n'
                        '    records = ({"word": 7}, {"word": 19})\n'
                        f'    banks = {tuple(banks)!r}\n'
                        '    config = tuple(Register(kind, bank + ".VALUE", index + 3)\n'
                        '                   for index, bank in enumerate(banks) for kind in ("write", "expect"))\n'
                        '    return Scenario("functional", sequence, seed=seed, csr_config=config,\n'
                        '                    inputs={"stimulus": records}, expected={"result": (StreamExpectation(records),)})\n')
    execute("rtest", "--validate")
    execute("rtest", "--run", "--itf", interface, "--test", "functional")
    result = run / f"dv/rtl/functional/interfaces/{interface}/results/functional"
    record = json.loads((result / "run.json").read_text())
    assert record["status"] == "PASS" and record["checks_executed"] >= 2
    assert record["inputs_applied"] >= 2 and record["checks_failed"] == 0
    assert (result / "results.xml").is_file()
    assert (result / "actual/result.vec").is_file() or (result / "actual/result.jsonl").is_file()
    events = [json.loads(line) for line in (result / "control.jsonl").read_text().splitlines()]
    accesses = [event for event in events if event["op"] in {"csr_read", "csr_write"}]
    assert all(event["requested_at_ps"] <= event["time_ps"] for event in accesses)
    writes = [event for event in accesses if event["op"] == "csr_write"]
    assert len(writes) == 2 * len(banks)
    for index, (bank, binding) in enumerate(banks.items()):
        clock = "fast_i" if binding["domain"] == "compute" else "slow_i"
        changes = [event for event in writes if event["domain"] == bank]
        assert [(event["phase"], event["requested_value"], event["value"], event["clock"])
                for event in changes] == [("CONFIG", index + 3, index + 3, clock),
                                          ("FUNCTIONAL", index + 10, index + 10, clock)]


@pytest.mark.integration
@pytest.mark.parametrize("depth,numeric", ((1, False), (5, False), (1, True)))
def test_two_streams_ignore_pipeline_depth(tmp_path, depth, numeric, capsys, monkeypatch):
    """Run identical authored data on two independent clocks and real RTL depths."""
    tools = ("slang", "make", "verilator", "cocotb-config")
    missing = [name for name in tools if not shutil.which(name)]
    if importlib.util.find_spec("cocotb") is None:
        missing.append("cocotb")
    if missing:
        pytest.skip("real pipeline prerequisites unavailable: " + ", ".join(missing))
    cli = FlexSoCCLI()
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))

    def execute(*args):
        """Run a public stage and retain diagnostics on failure."""
        status = cli([str(arg) for arg in args])
        captured = capsys.readouterr()
        assert status == 0, (args, captured.out, captured.err)

    execute("config", "--init", "--ws", run, "--name", "dual")
    settings = run / ".fx/settings.json"
    values = json.loads(settings.read_text())
    values.update(csr_banks={}, clock_domains=[
        {"name": name, "clock": clock, "reset": "rst_ni", "reset_polarity": "active_low", "period_ns": period}
        for name, clock, period in (("first", "clk_a_i", 10), ("second", "clk_b_i", 14))
    ], verification_interfaces={
        "input_a": {"direction": "input", "clock": "clk_a_i", "valid": "a_valid_i", "fields": {"data": "a_data_i"}},
        "output_a": {"direction": "output", "clock": "clk_a_i", "valid": "a_valid_o", "fields": {"data": "a_data_o"}},
        "input_b": {"direction": "input", "clock": "clk_b_i", "valid": "b_valid_i", "ready": "b_ready_o",
                    "fields": {"data": "b_data_i"}},
        "output_b": {"direction": "output", "clock": "clk_b_i", "valid": "b_valid_o", "ready": "b_ready_i",
                     "fields": {"data": "b_data_o"}},
    })
    settings.write_text(json.dumps(values))
    execute("config", "--validate")
    core = run / "design/rtl/core/dual_core.sv"
    core.parent.mkdir(parents=True)
    core.write_text('''module dual_core #(parameter int DEPTH = DEPTH_VALUE) (
    input logic clk_a_i,
    input logic clk_b_i,
    input logic rst_ni,
    input logic a_valid_i,
    input logic [7:0] a_data_i,
    output logic a_valid_o,
    output logic [7:0] a_data_o,
    input logic b_valid_i,
    input logic [7:0] b_data_i,
    output logic b_ready_o,
    output logic b_valid_o,
    output logic [7:0] b_data_o,
    input logic b_ready_i
);
    logic [DEPTH-1:0] a_valid, b_valid;
    logic [DEPTH-1:0][7:0] a_data, b_data;
    assign a_valid_o = a_valid[DEPTH-1];
    assign a_data_o = a_data[DEPTH-1];
    assign b_valid_o = b_valid[DEPTH-1];
    assign b_data_o = b_data[DEPTH-1];
    assign b_ready_o = !b_valid_o || b_ready_i;
    always_ff @(posedge clk_a_i or negedge rst_ni) begin
        if (!rst_ni) begin
            a_valid <= '0;
            a_data <= '0;
        end else begin
            a_valid[0] <= a_valid_i;
            a_data[0] <= a_data_i + 8'd1;
            for (int i = 1; i < DEPTH; i++) begin
                a_valid[i] <= a_valid[i-1];
                a_data[i] <= a_data[i-1];
            end
        end
    end
    always_ff @(posedge clk_b_i or negedge rst_ni) begin
        if (!rst_ni) begin
            b_valid <= '0;
            b_data <= '0;
        end else if (b_ready_o) begin
            b_valid[0] <= b_valid_i;
            b_data[0] <= b_data_i + 8'd2;
            for (int i = 1; i < DEPTH; i++) begin
                b_valid[i] <= b_valid[i-1];
                b_data[i] <= b_data[i-1];
            end
        end
    end
endmodule
'''.replace("DEPTH_VALUE", str(depth)))
    for args in (("rtl", "--validate"), ("rtl", "--top", "--itf", "reg_iface"),
                 ("flist", "--run", "--itf", "reg_iface"), ("graph", "--run", "--itf", "reg_iface"),
                 ("tb", "--setup", "--itf", "reg_iface", "--period-ns", "10"),
                 ("tb", "--validate", "--itf", "reg_iface"), ("rtest", "--setup")):
        execute(*args)
    # The following scenario is identical for both elaborated pipeline depths.
    source = run / "dv/rtl/functional/scenarios/functional.py"
    source.write_text('''from support import Scenario, StreamExpectation

INPUTS = {
    "input_a": ({"data": 1}, {"data": 2}, {"data": 3}),
    "input_b": ({"data": 10}, {"data": 20}, {"data": 30}),
}

async def release_b(ctx):
    """Wait for real valid, check stall stability, then allow acceptance."""
    await ctx.wait_event("clk_b_i", "b_valid_o")
    await ctx.hold("output_b", 3)
    await ctx.set_backpressure("output_b", True)

async def sequence(ctx):
    """Drive two independent sources concurrently, with one stalled sink."""
    await ctx.set_backpressure("output_b", False)
    await ctx.parallel(ctx.send("input_a"), ctx.send("input_b"), release_b(ctx))
    await ctx.wait_checked("output_a")
    await ctx.wait_checked("output_b")

def build(seed=1):
    """Predict values, not the cycle in which they will arrive."""
    expected = {
        "output_a": (StreamExpectation(tuple({"data": item["data"] + 1} for item in INPUTS["input_a"])),),
        "output_b": (StreamExpectation(tuple({"data": item["data"] + 2} for item in INPUTS["input_b"])),),
    }
    if NUMERIC_REFERENCE:
        expected["output_b"] = (StreamExpectation(
            tuple({"data": (item["data"] + 2.125) / 16} for item in INPUTS["input_b"]),
            numeric={"data": {"width": 8, "signed": False, "fractional_bits": 4,
                              "atol": 0.0625, "rtol": 0.0}}),)
    return Scenario("functional", sequence, seed=seed, model_config={"offset_a": 1, "offset_b": 2},
                    inputs=INPUTS, expected=expected)
'''.replace("NUMERIC_REFERENCE", repr(numeric)))
    execute("rtest", "--validate")
    execute("rtest", "--run", "--itf", "reg_iface", "--test", "functional")
    result = run / "dv/rtl/functional/interfaces/reg_iface/results/functional"
    assert json.loads((result / "run.json").read_text())["status"] == "PASS"
    config = json.loads((result / "config.json").read_text())
    assert config["rtl_parameters"] == {} and config["csr_config"] == []
    assert config["model_config"] == {"offset_a": 1, "offset_b": 2}
    for name in ("input_a", "input_b"):
        assert (result / "accepted" / f"{name}.vec").read_bytes() == (result / "inputs" / f"{name}.vec").read_bytes()
    for name in ("output_a", "output_b"):
        actual = result / "actual" / f"{name}.vec"
        if numeric and name == "output_b":
            assert actual.read_text().splitlines() == ["0c", "16", "20"]
            rows = [json.loads(line) for line in (result / "expected/output_b.numeric.jsonl").read_text().splitlines()]
            assert [row["ordinal"] for row in rows] == [0, 1, 2]
            assert [row["reference"]["data"] for row in rows] == [12.125/16, 22.125/16, 32.125/16]
        else:
            assert actual.read_bytes() == (result / "expected" / f"{name}.vec").read_bytes()
    # Prove the first observation follows the real physical pipeline latency;
    # this assertion belongs to the test of the framework, not the authored oracle.
    events = [json.loads(line) for line in (result / "control.jsonl").read_text().splitlines()]
    first_input = next(event["time_ps"] for event in events if event["op"] == "input_accepted" and event["interface"] == "input_a")
    first_output = next(event["time_ps"] for event in events if event["op"] == "output_observed" and event["interface"] == "output_a")
    assert first_output - first_input == depth * 10000
