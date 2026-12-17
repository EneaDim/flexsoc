"""Exercise tutorial L1 and RTL workflows using real public CLI processes."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import importlib.util
import json
import os
import shutil
import subprocess

import pytest


SCRIPT = TEST_REPOSITORY / "scripts/run_ip_flow.py"
REPOSITORY = SCRIPT.parents[1]


@pytest.mark.e2e
@pytest.mark.parametrize("width", (32, 64))
@pytest.mark.parametrize("buffered", (False, True))
def test_axi_memory_soc(tmp_path, width, buffered):
    """Execute the public AXI4 SoC flow with real Cocotb master traffic and RTL RAM."""
    required = ("fx", "slang", "verilator", "verilator_coverage", "cocotb-config", "verible-verilog-syntax", "verible-verilog-lint")
    if width == 32 and not buffered:
        required += ("yosys", "sby", "bitwuzla", "yosys-smtbmc", "timeout")
    missing = [tool for tool in required if shutil.which(tool) is None]
    missing += [module for module in ("hjson", "cocotb", "cocotb_bus", "cocotbext.axi")
                if importlib.util.find_spec(module.split(".")[0]) is None]
    if missing:
        pytest.skip("Native AXI memory prerequisites unavailable: " + ", ".join(missing))
    run = tmp_path / "run"
    fixture = REPOSITORY / "tests/fixtures/soc/axi_memory"
    environment = dict(os.environ, XDG_CONFIG_HOME=str(tmp_path / "xdg"))

    def execute(*args, screening=False):
        """Call one actual public command and preserve its diagnostic output."""
        result = subprocess.run(["fx", *map(str, args), "--ws", str(run), "--isolated"],
                                cwd=REPOSITORY, env=environment, capture_output=True,
                                text=True, timeout=1000)
        if screening:
            try:
                observed = json.loads(result.stdout)
            except json.JSONDecodeError as exc:
                pytest.fail(f"Screening did not return JSON: {args!r}; "
                            f"exit={result.returncode}; stderr={result.stderr!r}; "
                            f"stdout prefix={result.stdout[:1000]!r}; {exc}")
            assert observed["technical_status"] in {"PASS", "REVIEW", "FAIL"}
            assert result.returncode == (1 if observed["technical_status"] == "FAIL" else 0), (args, result.stderr)
            assert (observed["freshness"], observed["integrity"], observed["upstream"]) == ("CLEAN", "VERIFIED", "CLEAN")
            return observed["details"]
        assert result.returncode == 0, (args, result.stdout, result.stderr)

    execute("config", "--init", "--name", "demo_soc", "--kind", "soc")
    shutil.copyfile(fixture / "settings.json", run / ".fx/settings.json")
    execute("config", "--validate")
    execute("soc", "--setup", "--itf", "axi")
    authored = run / "design/soc"
    shutil.copyfile(fixture / "soc.hjson", authored / "soc.hjson")
    document = json.loads((fixture / "xbar.hjson").read_text())
    document.update(addr_width=width, data_width=width)
    if buffered:
        document["nodes"][0]["pipeline"] = document["nodes"][2]["pipeline"] = True
    (authored / "xbar.hjson").write_text(json.dumps(document))
    execute("soc", "--import", "--library", REPOSITORY / "hw/ips")
    execute("soc", "--validate")
    execute("model", "--setup", "--lang", "python")
    assert (run / "design/model/demo_soc_model.py").is_file()
    execute("model", "--validate")
    execute("mtest", "--setup", "--lang", "python")
    model_scenario = run / "dv/model/scenarios/functional.py"
    entry = run / "dv/model/demo_soc_model_tests.py"
    assert "Independent inputs" in entry.read_text()
    model_scenario.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REPOSITORY / "tests/fixtures/soc/model_tests.py", entry)
    shutil.copyfile(fixture / "dv/model/scenarios/functional.py", model_scenario)
    execute("mtest", "--validate")
    execute("mtest", "--run")
    model_result = json.loads((run / "dv/model/results/summary.json").read_text())
    assert model_result["status"] == "PASS" and model_result["cases"] == {"functional": "PASS"}
    execute("soc", "--run")
    variant = run / "design/rtl/interfaces/axi"
    assert {path.name for path in (variant / "xbar").iterdir()} == {"xbar_main.sv", "axi_main_pkg.sv"}
    assert not (variant / "sources.f").exists()
    execute("flist", "--run", "--itf", "axi")
    execute("graph", "--run", "--itf", "axi")
    execute("lint", "--run", "--itf", "axi", "--tool", "all")
    execute("lint", "--validate", "--itf", "axi", "--tool", "all")
    execute("sdc", "--run", "--itf", "axi")
    execute("sdc", "--validate", "--itf", "axi")
    for scope in ("cdc", "rdc"):
        result = execute(scope, "--run", "--itf", "axi", "--json", screening=True)
        execute(scope, "--validate", "--itf", "axi")
        assert result["interface"] == "axi" and len(result["checks"]) == (17 if scope == "cdc" else 18)
    execute("tb", "--setup", "--itf", "axi")
    execute("tb", "--validate", "--itf", "axi")
    relative = "dv/rtl/functional/scenarios"
    execute("rtest", "--setup")
    scaffold = run / relative / "functional.py"
    assert "SoC fabric:" in scaffold.read_text()
    # The fixture represents editing the scaffold, including the scenario ID.
    edited = scaffold.with_name("axi_memory.py")
    scaffold.rename(edited)
    shutil.copyfile(fixture / relative / edited.name, edited)
    execute("rtest", "--validate")
    execute("rtest", "--run", "--itf", "axi", "--test", "axi_memory", "--coverage", "--no-waves")
    report = run / "dv/rtl/functional/interfaces/axi/results/axi_memory/run.json"
    assert not (report.parent / "wave.fst").exists()
    execute("coverage", "--run", "--itf", "axi")
    execute("coverage", "--validate", "--itf", "axi")
    coverage = json.loads((run / "dv/rtl/functional/coverage/axi/summary.json").read_text())
    assert coverage["total"]["total"] > 0 and "uncovered" not in coverage
    if width == 32 and not buffered:
        # Prove a real memory subsystem from the same SoC source closure, not
        # the entire system. The explicit harness constrains only startup reset.
        execute("formal", "--setup")
        formal = run / "dv/rtl/formal"
        harness = formal / "harness/memory_response_fpv.sv"
        harness.write_text("""module memory_response_fpv (
    input logic clk_i, rst_ni, req_i, we_i, addr_i,
    input logic [31:0] wdata_i,
    input logic [3:0] be_i
);
    logic rvalid;
    logic [31:0] rdata;
    logic started = 1'b0;
    soc_memory #(.Words(2)) dut (
        .clk_i, .rst_ni, .req_i, .we_i, .addr_i, .wdata_i, .be_i,
        .rvalid_o(rvalid), .rdata_o(rdata)
    );
    always @(posedge clk_i) begin
        Reset_M: assume (rst_ni == started);
        started <= 1'b1;
        if (started && rst_ni && $past(rst_ni))
            Response_A: assert (rvalid == $past(req_i));
        if (started && rst_ni && $past(rst_ni)) Response_C: cover (rvalid);
    end
endmodule
""")
        config = formal / "formal.json"
        proof = json.loads(config.read_text())
        proof["ip_top"] = "memory_response_fpv"
        config.write_text(json.dumps(proof))
        execute("formal", "--validate")
        execute("formal", "--run", "--scope", "ip", "--itf", "all")
        execute("formal", "--summary", "--scope", "ip", "--itf", "all", "--require-eligible")
    record = json.loads(report.read_text())
    assert record["status"] == "PASS" and record["checks_executed"] > 0
    assert record["inputs_applied"] > 0 and record["checks_failed"] == 0
