"""Exercise the complete DFT stage over actual Slang output."""

import pytest

from flexsoc.tasks.dv.rtl.crossing.encoding import unpack_document
from tests.support.cli import CLIClient
from tests.support.rtl import author_clocked_top, require_slang


@pytest.mark.eda
def test_real_dft_lifecycle(tmp_path):
    """Record an asserted reset failure, then detect edited shift-mode constraints."""
    require_slang()
    run = tmp_path / "ip"
    cli = CLIClient()
    author_clocked_top(cli, run)
    common = ("--ws", run, "--itf", "reg_iface", "--isolated")
    cli.execute("flist", "--run", *common).require()
    cli.execute("graph", "--run", *common).require()
    sdc = run / "probe.sdc"
    sdc.write_text("create_clock -period 10 [get_ports oscillator]\n"
                   "set_case_analysis 0 [get_ports clear]\n")
    result = unpack_document(cli.execute("dft", "--run", "--sdc", sdc, "--json", *common).require(1).json())
    assert result["technical_status"] == "FAIL"
    assert result["integrity"] == "VERIFIED" and result["freshness"] == "CLEAN"
    assert result["details"]["checks"][1]["status"] == "FAIL"
    assert not (run / "dv/rtl/cdc").exists()
    assert not (run / "dv/rtl/rdc").exists()
    sdc.write_text(sdc.read_text().replace("analysis 0", "analysis 1"))
    result = unpack_document(cli.execute("dft", "--summary", "--json", *common).require().json())
    assert result["freshness"] == "STALE"
    result = unpack_document(cli.execute("dft", "--run", "--sdc", sdc, "--json", *common).require().json())
    assert result["details"]["checks"][1]["finding_count"] == 0
    cli.execute("dft", "--validate", *common).require()


@pytest.mark.eda
@pytest.mark.parametrize("mode,expected", [("mux", 0), ("gate", 1)])
def test_real_event_bypass(tmp_path, mode, expected):
    """Exercise the shared Slang mux/gate extraction on actual shift-mode RTL."""
    require_slang()
    run = tmp_path / "ip"
    cli = CLIClient()
    author_clocked_top(cli, run)
    top = run / "design/rtl/interfaces/reg_iface/probe.sv"
    expression = "test_mode ? scan_clk : oscillator" if mode == "mux" else "scan_clk & test_mode"
    top.write_text(f"""module probe(input logic oscillator, input logic scan_clk,
                 input logic clear, input logic test_mode, input logic data_i, output logic data_o);
    wire shift_clk = {expression};
    always_ff @(posedge shift_clk or negedge clear)
        if (!clear) data_o <= 1'b0; else data_o <= data_i;
endmodule
""")
    common = ("--ws", run, "--itf", "reg_iface", "--isolated")
    cli.execute("flist", "--run", *common).require()
    cli.execute("graph", "--run", *common).require()
    sdc = run / "probe.sdc"
    sdc.write_text("create_clock -period 10 [get_ports scan_clk]\n"
                   "set_case_analysis 1 [get_ports clear]\n"
                   "set_case_analysis 1 [get_ports test_mode]\n")
    data = unpack_document(cli.execute("dft", "--run", "--sdc", sdc, "--json", *common).require().json())
    assert data["details"]["checks"][4]["finding_count"] == expected
    assert data["technical_status"] == "REVIEW"
    # A missing combinational cone must not masquerade as a successful mux
    # selection. The gate remains an explicit unresolved bypass obligation.
    if mode == "mux":
        assert data["details"]["sdc"]["mode"]["selected_muxes"]
        assert data["details"]["clock_partitions"] == [["scan_clk", "posedge"]]
    else:
        assert data["details"]["checks"][4]["findings"][0]["boundary_inputs"] == ["scan_clk", "test_mode"]
