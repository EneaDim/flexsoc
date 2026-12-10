"""Verify filelist and graph freshness through real CLI and EDA producers."""
from __future__ import annotations
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
from scripts.run_ip_flow import seed_fixture

import importlib.util
import json
import shutil

import pytest

from flexsoc.interfaces.cli.main import FlexSoCCLI


def test_real_filelist_graph_freshness_and_clock_intent(tmp_path, monkeypatch, capsys):
    """Config used by Top and RTL source edits invalidate dependent closure."""
    if shutil.which("slang") is None:
        pytest.skip("Slang executable is unavailable")
    missing = [name for name in ("hjson", "mako", "mistletoe")
               if importlib.util.find_spec(name) is None]
    if missing:
        pytest.skip("RegGen dependencies unavailable: " + ", ".join(missing))
    repository = TEST_REPOSITORY
    if not (repository / "vendor/opentitan_reggen/util/regtool.py").is_file():
        pytest.skip("vendored RegGen is unavailable")

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--ws", str(run), "--name", "demo"]) == 0
    seed_fixture(run, "single", 'design/rtl/csr', 'design/rtl/core', name="demo")
    # Even explicitly present formal sources are outside the functional closure.
    shutil.copytree(repository / "tests/fixtures/single/dv/rtl/formal",
                    run / "dv/rtl/formal")
    assert cli(["config", "--validate"]) == 0
    for args in (("csr", "--validate"), ("csr", "--rtl"),
                 ("rtl", "--validate"), ("rtl", "--top", "--itf", "reg_iface"),
                 ("flist", "--run", "--itf", "reg_iface"),
                 ("graph", "--run", "--itf", "reg_iface")):
        assert cli(list(args)) == 0, f"real producer failed: {args}"

    interface = run / "design/rtl/interfaces/reg_iface"
    outputs = (interface / "flist/rtl.f", interface / "flist/rtl.f.json",
               interface / "graph/graph.json", interface / "graph/ast.json")
    listing = outputs[0].read_text()
    assert "dv/rtl/formal" not in listing and "_assert_fpv.sv" not in listing
    before = {path: path.stat().st_mtime_ns for path in outputs}
    settings = run / ".flexsoc/settings.json"
    config = json.loads(settings.read_text(encoding="utf-8"))
    config["clock_domains"] = [{"name": "main", "clock": "clk_i",
                                "reset": "rst_ni", "reset_polarity": "active_low"}]
    settings.write_text(json.dumps(config), encoding="utf-8")
    assert cli(["config", "--validate"]) == 0
    capsys.readouterr()
    for name in ("flist", "graph"):
        assert cli([name, "--summary", "--itf", "reg_iface", "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["evidence_state"] == "STALE"
    assert {path: path.stat().st_mtime_ns for path in outputs} == before

    # Regenerate explicitly; read-only views have not altered the artifacts.
    for args in (("rtl", "--top", "--itf", "reg_iface", "--force"),
                 ("flist", "--run", "--itf", "reg_iface", "--force"),
                 ("graph", "--run", "--itf", "reg_iface", "--force")):
        assert cli(list(args)) == 0, args

    # Editing an actual RTL source invalidates both saved producer results.
    core = run / "design/rtl/core/demo_core.sv"
    core.write_text(core.read_text(encoding="utf-8") + "\n// Source revision.\n",
                    encoding="utf-8")
    capsys.readouterr()
    for name in ("flist", "graph"):
        assert cli([name, "--summary", "--itf", "reg_iface", "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["evidence_state"] == "STALE"


def test_custom_core_entry_survives_top_filelist_and_graph(tmp_path, monkeypatch, capsys):
    """Use unrelated public top, source filename and module names with real Slang."""
    if shutil.which("slang") is None:
        pytest.skip("Slang executable is unavailable")
    repository = TEST_REPOSITORY
    monkeypatch.chdir(repository)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--ws", str(run), "--name", "widget",
                "--core-file", "frontend/entry.sv", "--core-module", "processing_engine"]) == 0
    settings = run / ".flexsoc/settings.json"
    data = json.loads(settings.read_text())
    data.update(csr_banks={}, clock_domains=[{"name": "main", "clock": "clk_i",
                    "reset": "rst_ni", "reset_polarity": "active_low"}])
    settings.write_text(json.dumps(data))
    core = run / "design/rtl/core/frontend/entry.sv"
    core.parent.mkdir(parents=True)
    core.write_text('''module processing_engine #(parameter logic INIT = 1'b0) (
    input logic clk_i, input logic rst_ni, input logic d_i, output logic q_o);
    always_ff @(posedge clk_i or negedge rst_ni)
        if (!rst_ni) q_o <= INIT; else q_o <= d_i;
endmodule
module unrelated(input logic i, output logic o); assign o = i; endmodule
''')
    assert cli(["config", "--validate"]) == 0
    assert cli(["rtl", "--validate"]) == 0
    for interface in ("reg_iface", "tlul", "axi_lite"):
        for stage, action in (("rtl", "--top"), ("flist", "--run"), ("graph", "--run")):
            assert cli([stage, action, "--itf", interface]) == 0, (stage, interface)
        variant = run / "design/rtl/interfaces" / interface
        top = (variant / "widget.sv").read_text()
        assert "module widget" in top and "processing_engine #(" in top
        assert ".INIT(INIT)" in top and "u_core (" in top
        assert str(core) in (variant / "flist/rtl.f").read_text().splitlines()
        graph = json.loads((variant / "graph/graph.json").read_text())
        assert graph["top"] == "widget"
        assert {port["name"] for port in graph["ports"]} == {"clk_i", "rst_ni", "d_i", "q_o"}
    assert not (run / "design/rtl/core/widget_core.sv").exists()
    # The selection participates in the existing top input fingerprint.
    assert cli(["config", "--core-file", "frontend/entry.sv", "--core-module", "unrelated"]) == 0
    assert cli(["config", "--validate"]) == 0
    for interface in ("reg_iface", "tlul", "axi_lite"):
        capsys.readouterr()
        assert cli(["flist", "--summary", "--itf", interface, "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["evidence_state"] == "STALE"
