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
    from flexsoc.tasks.design.rtl.graph.ast import read_ast
    import json
    assert paths[0].name == "ast.json.gz"
    assert json.loads(paths[1].read_text())["schema"] == 2
    assert read_ast(paths[0])["design"]["members"]
    assert not paths[0].with_name("ast.json").exists()
    assert produced["boundary"] is not None
    graph = run / "design/rtl/interfaces/reg_iface/graph"
    observed = [*paths, *graph.glob("*.json"), graph / "slang.log"]
    before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in observed}
    for action in ("--summary", "--show"):
        recorded = cli.execute("graph", action, *common, "--json").require().json()
        assert recorded["interface"] == "reg_iface"
    assert before == {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in observed}


def test_validate_refreshes_structural_inputs_not_edited_outputs(tmp_path):
    """Exercise the complete native setup/edit/validate lifecycle with real Slang."""
    import os
    from flexsoc.tasks.core.evidence.store import EvidenceStore

    require_slang()
    run = tmp_path / 'run'
    cli = CLIClient()
    author_clocked_top(cli, run)
    common = ('--ws', run, '--itf', 'reg_iface', '--isolated')
    cli.execute('flist', '--setup', *common).require()
    for stage in ('flist', 'graph'):
        cli.execute(stage, '--validate', *common).require()
    store = EvidenceStore(run)
    for stage in ('flist', 'graph'):
        entry = store.inspect_one(f'design/rtl/{stage}/reg_iface')
        assert (entry.freshness, entry.integrity) == ('CLEAN', 'VERIFIED')
        artifacts = {run / name: ((run / name).read_bytes(), (run / name).stat().st_mtime_ns)
                     for name in entry.outputs}
        record = entry.record.read_bytes()
        os.utime(entry.record, ns=(1, 1))
        cli.execute(stage, '--validate', *common).require()
        assert entry.record.read_bytes() == record and entry.record.stat().st_mtime_ns > 1
        assert artifacts == {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in artifacts}
    seed = run / '.fx/rtl/reg_iface/inputs.f'
    seed.write_text(seed.read_text() + '# edited source selection\n')
    assert cli.execute('flist', '--summary', *common, '--json').require().json()['status'] == 'STALE'
    cli.execute('flist', '--validate', *common).require()
    cli.execute('graph', '--validate', *common).require()
    for stage, name in (('graph', 'graph.json'), ('flist', 'rtl.f')):
        output = run / f'design/rtl/interfaces/reg_iface/{stage}/{name}'
        record = store.inspect_one(f'design/rtl/{stage}/reg_iface').record
        before = record.read_bytes()
        output.write_bytes(output.read_bytes() + b'\n')
        assert cli.execute(stage, '--validate', *common).exit_code != 0
        assert record.read_bytes() == before


def test_discover_from_current_native_graph(tmp_path):
    """Read actual Slang candidates, add missing intent and preserve authored periods."""
    import json

    require_slang()
    run = tmp_path / "run"
    cli = CLIClient()
    author_clocked_top(cli, run)
    settings = run / ".fx/settings.json"
    values = json.loads(settings.read_text())
    del values["clock_domains"]
    settings.write_text(json.dumps(values))
    cli.execute("config", "--validate", "--ws", run, "--isolated").require()
    common = ("--ws", run, "--itf", "reg_iface", "--isolated")
    cli.execute("flist", "--run", *common).require()
    observed = cli.execute("graph", "--run", *common, "--json").require().json()
    assert observed["clock_candidates"] == [{"name": "oscillator", "clock": "oscillator",
                                             "reset": "clear", "reset_polarity": "active_low"}]
    assert observed["clock_reset_issues"]
    cli.execute("config", "--discover", "reg_iface", "--ws", run, "--isolated").require()
    assert json.loads(settings.read_text())["clock_domains"] == observed["clock_candidates"]
    cli.execute("config", "--period", "oscillator", "20", "--ws", run, "--isolated").require()
    cli.execute("config", "--validate", "--ws", run, "--isolated").require()
    cli.execute("flist", "--validate", *common).require()
    cli.execute("graph", "--validate", *common).require()
    current = cli.execute("graph", "--show", *common, "--json").require().json()
    assert not current["clock_reset_issues"]
    before = settings.read_bytes()
    cli.execute("config", "--discover", "reg_iface", "--ws", run, "--isolated").require()
    assert settings.read_bytes() == before
