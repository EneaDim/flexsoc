"""Exercise all three structural consumers over one persisted native Graph."""
import json

import pytest

from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.dv.rtl.crossing.encoding import unpack_document
from tests.support.cli import CLIClient
from tests.support.rtl import author_clocked_top, require_slang


@pytest.mark.eda
def test_shared_graph_preserves_inter_instance_dependencies(tmp_path):
    """Detect crossings between replicated child instances without external IP contracts."""
    require_slang()
    run = tmp_path / "ip"
    cli = CLIClient()
    author_clocked_top(cli, run)
    common = ("--ws", run, "--itf", "reg_iface", "--isolated")
    settings = run / ".fx/settings.json"
    config = json.loads(settings.read_text())
    config["clock_domains"].append({"name": "receiver", "clock": "receiver_clk",
                                    "reset": "receiver_reset", "reset_polarity": "active_low",
                                    "period_ns": 15.0})
    config["clock_relationships"] = [{"clocks": ["oscillator", "receiver_clk"],
                                      "relation": "asynchronous"}]
    settings.write_text(json.dumps(config))
    cli.execute("config", "--validate", "--ws", run, "--isolated").require()
    top = run / "design/rtl/interfaces/reg_iface/probe.sv"
    top.write_text("""module child(input logic clk_i, rst_ni, data_i, output logic data_o);
    always_ff @(posedge clk_i or negedge rst_ni)
        if (!rst_ni) data_o <= 1'b0; else data_o <= data_i;
endmodule
module probe(input logic oscillator, clear, receiver_clk, receiver_reset,
             input logic data_i, output logic data_o);
    logic middle;
    child a (.clk_i(oscillator), .rst_ni(clear), .data_i(data_i), .data_o(middle));
    child b (.clk_i(receiver_clk), .rst_ni(receiver_reset), .data_i(middle), .data_o(data_o));
endmodule
""")
    cli.execute("flist", "--run", *common).require()
    cli.execute("graph", "--run", *common).require()
    graph = run / "design/rtl/interfaces/reg_iface/graph"
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in graph.iterdir() if p.is_file()}

    cdc = unpack_document(cli.execute("cdc", "--run", "--json", *common).require(1).json())
    rdc = unpack_document(cli.execute("rdc", "--run", "--json", *common).require().json())
    for result, rule, expected in ((cdc, "CDC-004", "FAIL"), (rdc, "RDC-009", "REVIEW")):
        row, = next(check["findings"] for check in result["details"]["checks"] if check["id"] == rule)
        assert row["source"]["name"] == "probe.a.data_o"
        assert row["destination"]["name"] == "probe.b.data_o"
        assert row["assessment"] == expected

    # An engineering review must not turn a structural violation into PASS.
    reviewed = unpack_document(cli.execute("cdc", "--accept", "all", "-m", "Test-only review",
                    "--reviewer", "pytest", "--reference", "native hierarchy probe",
                    "--json", *common).require().json())
    assert reviewed["technical_status"] == reviewed["review"]["status"] == "FAIL"

    sdc = run / "probe.sdc"
    sdc.write_text("create_clock -period 10 [get_ports oscillator]\n"
                   "create_clock -period 15 [get_ports receiver_clk]\n"
                   "set_case_analysis 1 [get_ports clear]\n"
                   "set_case_analysis 1 [get_ports receiver_reset]\n")
    dft = unpack_document(cli.execute("dft", "--run", "--sdc", sdc, "--json", *common).require().json())
    assert dft["details"]["clock_partitions"] == [["oscillator", "posedge"], ["receiver_clk", "posedge"]]
    assert dft["technical_status"] == "REVIEW"
    assert next(check for check in dft["details"]["checks"] if check["id"] == "DFT-002")["finding_count"] == 0

    store = EvidenceStore(run)
    for scope, result in (("cdc", cdc), ("rdc", rdc), ("dft", dft)):
        assert result["freshness"] == "CLEAN" and result["integrity"] == "VERIFIED"
        inputs = store.inspect_one(f"dv/rtl/{scope}/reg_iface").inputs
        assert (graph / "graph.json").relative_to(run).as_posix() in inputs
        assert any(p.name.startswith("ast.json") and p.relative_to(run).as_posix() in inputs for p in before)
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in before} == before
