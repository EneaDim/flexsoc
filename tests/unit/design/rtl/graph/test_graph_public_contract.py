"""Exercise the GRAPH public stage against real Slang structural observations."""
from pathlib import Path

from tests.support.cli import CLIClient
from tests.support.rtl import author_clocked_top, require_slang


def test_graph_run_and_recorded_views(tmp_path):
    """Run the selected producer and verify its recorded result without rerunning it."""
    require_slang()
    run = tmp_path / "run"
    cli = CLIClient()
    author_clocked_top(cli, run)
    common = ("--ws", run, "--itf", "reg_iface", "--isolated")
    cli.execute("flist", "--run", *common).require()
    produced = cli.execute("graph", "--run", *common, "--json").require().json()
    assert produced["status"] == "CLEAN" and produced["integrity"] == "VERIFIED"
    assert {port["name"] for port in produced["ports"]} == {"oscillator", "clear", "data_i", "data_o"}
    paths = [Path(produced[key]) for key in ("ast", "index", "log")]
    assert produced["boundary"] is not None
    graph = run / "design/rtl/interfaces/reg_iface/graph"
    observed = [*paths, *graph.glob("*.json"), graph / "slang.log"]
    before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in observed}
    for action in ("--summary", "--show"):
        recorded = cli.execute("graph", action, *common, "--json").require().json()
        assert recorded["interface"] == "reg_iface"
    assert before == {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in observed}
