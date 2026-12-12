"""Exercise L1 and interface-scoped L2 Trace with real Model Tests."""
import json

from flexsoc.interfaces.cli.main import FlexSoCCLI
from flexsoc.executors.process import snapshot_files
from scripts.run_ip_flow import seed_fixture


def test_l2_trace_missing_execution_and_independent_l1(tmp_path, capsys, monkeypatch):
    """A missing RTL run is diagnostic, never a proof or a change to L1."""
    cli, run = FlexSoCCLI(), tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))

    def invoke(*args, expected=0):
        """Invoke the actual public command and preserve its exit semantics."""
        code = cli(list(args))
        output = capsys.readouterr()
        assert code == expected, (args, output.out, output.err)
        return json.loads(output.out) if "--json" in args and code == 0 else output.out

    invoke("config", "--init", "--ws", str(run), "--name", "demo", "--version", "1.0.0")
    invoke("config", "--validate")
    seed_fixture(run, "single", "spec", "design/model", "dv/model")
    for stage in ("spec", "model", "mtest"):
        invoke(stage, "--validate")
    invoke("mtest", "--run")
    invoke("trace", "--run")
    l1 = invoke("qualify", "--run", "--level", "L1", "--itf", "all", "--json")
    assert l1["status"] == "QUALIFIED"
    invoke("trace", "--run", "--level", "L2", expected=2)
    # Missing reports are observations, not command failures. The shared
    # runtime scope established by REV-01 is used when no interface is explicit.
    invoke("trace", "--run", "--level", "L1", "--itf", "reg_iface", expected=2)
    assert invoke("trace", "--summary", "--level", "L2", "--itf", "reg_iface", "--json")["status"] == "NOT_RUN"
    seed_fixture(run, "single", "dv/rtl/functional")
    for bus in ("reg_iface", "tlul", "axi_lite"):
        result = invoke("trace", "--run", "--level", "L2", "--itf", bus, "--json")
        assert result["level"] == "L2" and result["interface"] == bus
        assert result["evidence_state"] == "CLEAN" and result["issues"]
        assert result["scenarios"] and set(result["scenarios"].values()) == {"NOT_RUN"}
        assert result["rtl_covered"] == 0 < result["rtl_required"]
    assert invoke("qualify", "--show", "--level", "L1", "--itf", "all", "--json")["status"] == "QUALIFIED"
    before = snapshot_files(run)
    for bus in ("reg_iface", "tlul", "axi_lite"):
        result = invoke("trace", "--show", "--level", "L2", "--itf", bus, "--json")
        assert result["interface"] == bus and result["evidence_state"] == "CLEAN"
        assert any(row["rtl_results"] for row in result["rows"])
        assert "RTL tests" in invoke("trace", "--show", "--level", "L2", "--itf", bus)
    assert snapshot_files(run) == before
    # An additional authored factory is not in the old file inventory. Its
    # presence must invalidate every previous per-interface Trace snapshot.
    scenario = run / "dv/rtl/functional/scenarios"
    (scenario / "additional.py").write_text("def build():\n    pass\n")
    for bus in ("reg_iface", "tlul", "axi_lite"):
        assert invoke("trace", "--summary", "--level", "L2", "--itf", bus, "--json")["freshness"] == "STALE"
    invoke("trace", "--run", "--level", "L2", "--itf", "tlul")
    assert invoke("trace", "--summary", "--level", "L2", "--itf", "tlul", "--json")["scenarios"]["additional"] == "NOT_RUN"
    assert invoke("trace", "--summary", "--level", "L2", "--itf", "reg_iface", "--json")["freshness"] == "STALE"
    assert invoke("qualify", "--show", "--level", "L1", "--itf", "all", "--json")["status"] == "QUALIFIED"
    # Tampering with the published report cannot create a valid current Trace.
    report = run / ".fx/trace/L2/tlul/summary.json"
    report.write_text(report.read_text() + "\n")
    assert invoke("trace", "--summary", "--level", "L2", "--itf", "tlul", "--json")["integrity"] == "INVALID"
    assert invoke("qualify", "--show", "--level", "L1", "--itf", "all", "--json")["status"] == "QUALIFIED"
    # Exercise shared scope persistence: L1 ignores the remembered interface;
    # L2 inherits it, and an explicit switch updates subsequent commands.
    monkeypatch.delenv("FLEXSOC_ISOLATED", raising=False)
    invoke("qualify", "--run", "--level", "L1", "--itf", "axi_lite", "--json")
    assert invoke("trace", "--show", "--level", "L1", "--json")["level"] == "L1"
    assert invoke("trace", "--run", "--level", "L2", "--json")["interface"] == "axi_lite"
    invoke("trace", "--run", "--level", "L2", "--itf", "tlul")
    current = invoke("trace", "--show", "--level", "L2", "--json")
    assert (current["level"], current["interface"]) == ("L2", "tlul")
    prefs = run / ".fx/cli_settings.json"
    saved = json.loads(prefs.read_text())
    assert saved["shared"]["itf"] == "tlul"
    assert "level" not in saved["shared"]
    assert "level" not in saved.get("trace", {})
    assert invoke("trace", "--show", "--json")["level"] == "L1"
    # Old preference files are read without implicit migration; a legacy level
    # must neither change a command default nor prevent an L1 inspection.
    saved["shared"]["level"] = "L3"
    prefs.write_text(json.dumps(saved))
    before = prefs.read_bytes()
    assert invoke("trace", "--show", "--json")["level"] == "L1"
    assert invoke("qualify", "--show", "--json")["level"] == "L1"
    assert prefs.read_bytes() == before
    result = invoke("package", "--save", "--itf", "all", "--library", str(tmp_path / "library"), "--json")
    assert result["level"] == "L1"
    assert json.loads(prefs.read_text())["shared"]["level"] == "L3"
    invoke("config", "--unset-option", "shared.level")
    assert "level" not in json.loads(prefs.read_text())["shared"]
