"""Exercise structural adapters without running native RTL producers."""
from flexsoc.reporting.structure import graph_document, lint_document
from flexsoc.reporting.__main__ import main
from flexsoc.interfaces.cli.main import FlexSoCCLI


def test_graph_edges_and_missing_integrity():
    """Only verified observed associations populate the graph view."""
    data = {"status": "CLEAN", "integrity": "VERIFIED", "top": "demo", "interface": "tlul",
            "ports": [{"name": "clk_i", "direction": "input", "role": "clock-candidate"}],
            "events": [{"port": "clk_i", "instance": "demo.u_core", "role": "clock-candidate", "edge": "posedge"}],
            "instances": ["demo", "demo.u_core"]}
    report = graph_document(data, [])
    assert report["sections"][1]["edges"][0]["target"] == "demo.u_core"
    assert report["sections"][2]["rows"][0]["code"] == "UNCONFIGURED_CLOCK"
    invalid = graph_document({**data, "integrity": "CORRUPT"}, [])
    assert not invalid["sections"][1]["edges"] and not invalid["result"]["ports"]


def test_lint_preserves_independent_states():
    """Do not turn analyzer results into one fabricated qualification state."""
    data = {"tools": [{"tool": "slang", "status": "STALE", "technical_status": "PASS"}],
            "diagnostics": [{"priority": "high", "owner": "ip"}]}
    report = lint_document(data)
    assert report["sections"][0]["rows"] == data["tools"]
    assert not report["states"]


def test_public_report_cli_writes_only_selected_output(tmp_path, capsys):
    """Use a real configured workspace to generate the unrun structural snapshot."""
    workspace = tmp_path / "ws"
    assert FlexSoCCLI()(["config", "--init", "--name", "probe", "--ws", str(workspace), "--isolated"]) == 0
    before = {p.relative_to(workspace): p.read_bytes() for p in workspace.rglob('*') if p.is_file()}
    output = tmp_path / "review"
    assert main(["graph", "--workspace", str(workspace), "--itf", "tlul", "--output", str(output)]) == 0
    assert (output / "index.html").is_file()
    assert before == {p.relative_to(workspace): p.read_bytes() for p in workspace.rglob('*') if p.is_file()}
