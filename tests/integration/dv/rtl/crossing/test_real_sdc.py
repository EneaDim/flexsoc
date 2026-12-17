"""Bind SDC against the native elaborated hierarchy, not synthetic tool success."""

import json
import shutil
import subprocess

import pytest

from flexsoc.tasks.dv.rtl.crossing.sdc import collect_objects, resolve_objects, resolve_sdc
from flexsoc.tasks.dv.rtl.crossing.structural import load_design
from tests.support.rtl import require_slang


@pytest.mark.eda
def test_real_hierarchical_clock_objects(tmp_path):
    """Match SDC port/pin symbols with the actual structural clock dependencies."""
    require_slang()
    source = tmp_path / "probe.sv"
    ast_path = tmp_path / "ast.json"
    source.write_text("""module divider(input logic clk_i, output logic clk_o);
  always_ff @(posedge clk_i) clk_o <= ~clk_o;
endmodule
module probe(input logic clk, input logic data, output logic capture);
  logic divided;
  divider u_div(.clk_i(clk), .clk_o(divided));
  always_ff @(posedge divided) capture <= data;
endmodule
""")
    process = subprocess.run(
        [shutil.which("slang"), "--single-unit", "--top", "probe",
         "--disable-instance-caching", "--ast-json", str(ast_path),
         "--ast-json-source-info", str(source)],
        capture_output=True, text=True, timeout=60,
    )
    assert process.returncode == 0, process.stdout + process.stderr
    ast = json.loads(ast_path.read_text())
    constraints = resolve_sdc("""create_clock -name ROOT -period 10 [get_ports clk]
create_generated_clock -name DIV -source [get_pins u_div/clk_i] \\
    -master_clock ROOT -divide_by 2 [get_pins u_div/clk_o]
""", ast, "probe")
    primary, generated = constraints.clocks
    design = load_design(ast, "probe")
    assert design.inputs[primary.target.symbol] == "clk"
    assert design.names[generated.target.symbol] == "probe.u_div.clk_o"
    assert design.event_root(generated.source.symbol)[0] == primary.target.symbol
    capture, = (reg for reg in design.registers.values() if reg.name == "probe.capture")
    assert design.event_root(capture.clock)[0] == generated.target.symbol
    from flexsoc.tasks.dv.rtl.crossing.sdc import bind_clock_intent
    effective, details = bind_clock_intent(constraints, design, {})
    assert not effective["clock_relationships"]
    binding = details["bindings"][-1]
    assert binding["status"] == "BOUND_GENERATED_REGISTER"
    assert binding["master"] == "ROOT" and binding["declared_period_ns"] == 20
    assert binding["waveform_status"] == "DECLARED_ONLY"
    assert resolve_objects("get_cells", ("u_div",), collect_objects(ast, "probe"), {})[0].kind == "cell"
    with pytest.raises(ValueError, match="unresolved get_pins"):
        resolve_sdc("create_clock -period 10 [get_pins u_div/missing]", ast, "probe")


@pytest.mark.eda
@pytest.mark.parametrize("scope", ["cdc", "rdc"])
def test_real_sdc_public_lifecycle(tmp_path, scope):
    """Consume actual generated and authored SDC, and detect changed input bytes."""
    from flexsoc.tasks.core.evidence.store import EvidenceStore
    from flexsoc.tasks.dv.rtl.crossing.encoding import unpack_document
    from tests.support.cli import CLIClient
    from tests.support.rtl import author_clocked_top

    require_slang()
    run = tmp_path / "run"
    cli = CLIClient()
    author_clocked_top(cli, run)
    common = ("--ws", run, "--itf", "reg_iface", "--isolated")
    cli.execute("flist", "--run", *common).require()
    cli.execute("graph", "--run", *common).require()
    generated = cli.execute("sdc", "--run", *common, "--json").require().json()
    from pathlib import Path
    selected = Path(generated["constraints"])
    cli.execute(scope, "--run", "--sdc", selected, *common).require(1)
    cli.execute("sdc", "--validate", *common).require()
    before = selected.read_bytes()
    result = unpack_document(cli.execute(scope, "--run", "--sdc", selected,
                                        *common, "--json").require().json())
    assert result["freshness"] == "CLEAN" and result["integrity"] == "VERIFIED"
    details = result["details"]["sdc"]
    assert details["path"] == selected.relative_to(run).as_posix()
    assert details["bindings"] == [{"clock": "oscillator", "domain": "oscillator", "status": "BOUND_PRIMARY"}]
    assert selected.read_bytes() == before
    record = EvidenceStore(run).inspect_one(f"dv/rtl/{scope}/reg_iface")
    assert details["path"] in record.inputs
    accepted = EvidenceStore(run).inspect_one("design/rtl/sdc/reg_iface")
    assert accepted.record.relative_to(run).as_posix() in record.inputs

    # Editing accepted SDC makes the old result stale; validation is not a rerun.
    selected.write_bytes(before + b"\n# Edited timing intent\n")
    cli.execute(scope, "--validate", *common, "--json").require(1)
    stale = cli.execute(scope, "--summary", *common, "--json").require().json()
    assert stale["freshness"] == "STALE"
    cli.execute("sdc", "--validate", *common).require()
    assert cli.execute(scope, "--summary", *common, "--json").require().json()["freshness"] == "STALE"

    # Select an independently authored file without invoking SDC production.
    authored = run / "authored.sdc"
    authored.write_text("create_clock -name ROOT -period 10 [get_ports oscillator]\n")
    fresh = cli.execute(scope, "--run", "--sdc", "authored.sdc", *common, "--json").require().json()
    assert fresh["details"]["sdc"]["path"] == "authored.sdc"
    assert fresh["freshness"] == "CLEAN"
    assert "authored.sdc" in EvidenceStore(run).inspect_one(f"dv/rtl/{scope}/reg_iface").inputs
    authored.write_text("source forbidden.tcl\n")
    cli.execute(scope, "--run", "--sdc", authored, *common).require(1)
    assert cli.execute(scope, "--summary", *common, "--json").require().json()["freshness"] == "STALE"
    no_sdc = cli.execute(scope, "--run", *common, "--json").require().json()
    assert "sdc" not in no_sdc["details"]
    assert no_sdc["freshness"] == "CLEAN"


@pytest.mark.eda
@pytest.mark.parametrize("mode, clock, reset", [(None, "", ""), (0, "ca", "ra"), (1, "cb", "rb")])
def test_real_stable_mode_event_roots(tmp_path, mode, clock, reset):
    """Check actual Slang mux extraction for clock and asynchronous reset selection."""
    from flexsoc.tasks.dv.rtl.crossing.findings import event_logic_findings
    from flexsoc.tasks.dv.rtl.crossing.sdc import bind_clock_intent

    require_slang()
    source = tmp_path / "mode.sv"
    ast_path = tmp_path / "mode.json"
    source.write_text("""module probe(input logic ca, cb, ra, rb, select_i, data,
  output logic q);
  logic clk, rst_n;
  assign clk = select_i ? cb : ca;
  assign rst_n = select_i ? rb : ra;
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) q <= 1'b0;
    else q <= data;
  end
endmodule
""")
    process = subprocess.run([shutil.which("slang"), "--single-unit", "--top", "probe",
                              "--disable-instance-caching", "--ast-json", str(ast_path), str(source)],
                             capture_output=True, text=True, timeout=60)
    assert process.returncode == 0, process.stdout + process.stderr
    ast = json.loads(ast_path.read_text())
    text = "" if mode is None else f"set_case_analysis {mode} [get_ports select_i]"
    design = load_design(ast, "probe")
    config, details = bind_clock_intent(resolve_sdc(text, ast, "probe"), design, {})
    reg, = design.registers.values()
    assert design.domain(reg.clock, reg.edge)[0] == clock
    assert design.domain(reg.reset, reg.reset_edge)[0] == reset
    assert len(details["mode"]["selected_muxes"]) == (0 if mode is None else 2)
    assert event_logic_findings(design, config)[0]["status"] == "REVIEW"
    assert event_logic_findings(design, config, reset=True)[0]["status"] == "REVIEW"


@pytest.mark.eda
def test_real_false_path_preserves_independent_crossings(tmp_path):
    """An asynchronous group and a false path do not waive unsafe RTL crossings."""
    from flexsoc.tasks.dv.rtl.cdc.checks import run_checks as run_cdc
    from flexsoc.tasks.dv.rtl.crossing.sdc import attach_sdc_result, bind_clock_intent
    from flexsoc.tasks.dv.rtl.rdc.checks import run_checks as run_rdc

    require_slang()
    source = tmp_path / "exception.sv"
    ast_path = tmp_path / "exception.json"
    source.write_text("""module probe(input logic ca, cb, ra, rb, data,
  output logic capture);
  logic launch;
  always_ff @(posedge ca or negedge ra)
    if (!ra) launch <= 1'b0; else launch <= data;
  always_ff @(posedge cb or negedge rb)
    if (!rb) capture <= 1'b0; else capture <= launch;
endmodule
""")
    process = subprocess.run([shutil.which("slang"), "--single-unit", "--top", "probe",
                              "--disable-instance-caching", "--ast-json", str(ast_path), str(source)],
                             capture_output=True, text=True, timeout=60)
    assert process.returncode == 0, process.stdout + process.stderr
    ast = json.loads(ast_path.read_text())
    constraints = resolve_sdc("""create_clock -name A -period 10 [get_ports ca]
create_clock -name B -period 12 [get_ports cb]
set_clock_groups -asynchronous -group A -group B
set_false_path -from [get_clocks A] -to [get_clocks B]
""", ast, "probe")
    config = {"clock_domains": [{"clock": "ca", "reset": "ra", "reset_polarity": "active_low"},
                                {"clock": "cb", "reset": "rb", "reset_polarity": "active_low"}]}
    design = load_design(ast, "probe", config)
    for run, identifier, expected in ((run_cdc, "CDC-004", "FAIL"), (run_rdc, "RDC-009", "REVIEW")):
        effective, details = bind_clock_intent(constraints, design, config)
        result = run(design, effective)
        attach_sdc_result(result, details, design)
        crossing, = next(check["findings"] for check in result["checks"] if check["id"] == identifier)
        assert crossing["assessment"] == expected
        assert crossing["sdc_exception_lines"] == [3, 4]
        assert details["exception_audit"]["pairs"][-1]["assessment_counts"] == {expected: 1}
