"""Exercise the expanded Ethernet allocation through the actual public CLI."""
import json

from flexsoc.executors.process import snapshot_files
from flexsoc.interfaces.cli.main import FlexSoCCLI
from scripts.run_ip_flow import fixture_settings, seed_fixture


def test_ethernet_trace_reports_new_scenarios_not_run(tmp_path, capsys):
    """L1 remains qualified; authored L2 scenarios alone never establish RTL PASS."""
    cli, run = FlexSoCCLI(), tmp_path / "run"

    def invoke(*args, expected=0):
        """Call the public command path and preserve real CLI diagnostics."""
        code = cli([*map(str, args), "--ws", str(run), "--isolated"])
        output = capsys.readouterr()
        assert code == expected, (args, output.out, output.err)
        return json.loads(output.out) if "--json" in args else None

    invoke("config", "--init", "--name", "ethernet", "--version", "1.0.0")
    settings = fixture_settings("ethernet")
    for domain in settings["clock_domains"]:
        domain.setdefault("period_ns", 10)
    (run / ".fx/settings.json").write_text(json.dumps(settings))
    invoke("config", "--validate")
    seed_fixture(run, "ethernet", "spec", "design/model", "dv/model", "dv/rtl/functional")
    for stage in ("spec", "model", "mtest"):
        invoke(stage, "--validate")
    invoke("mtest", "--run")
    model = invoke("mtest", "--show", "--json")
    assert len(model["cases"]) == 60 and set(model["cases"].values()) == {"PASS"}
    invoke("trace", "--run", "--level", "L1")
    assert invoke("qualify", "--run", "--level", "L1", "--itf", "all", "--json")["status"] == "QUALIFIED"
    for interface in ("reg_iface", "tlul", "axi_lite"):
        result = invoke("trace", "--run", "--level", "L2", "--itf", interface, "--json")
        assert len(result["scenarios"]) == 21
        assert set(result["scenarios"].values()) == {"NOT_RUN"}
        assert not result["unmapped"] and result["issues"]
        assert result["rtl_covered"] == 0 < result["rtl_required"] == 21
        assert set(result["qualification_allocations"]) == {"TP-CDC", "TP-L2"}
        assert all(row["status"] == "DEFERRED_TO_QUALIFICATION"
                   for row in result["qualification_allocations"].values())
        assert not any("TP-CDC" in issue or "TP-L2" in issue for issue in result["issues"])
        assert result["evidence_state"] == "CLEAN"
        before = snapshot_files(run)
        assert invoke("trace", "--show", "--level", "L2", "--itf", interface, "--json")["scenarios"] == result["scenarios"]
        assert snapshot_files(run) == before
    assert invoke("qualify", "--show", "--level", "L1", "--itf", "all", "--json")["status"] == "QUALIFIED"
    # The real native gates have not run. Allocating them must not award PASS.
    invoke("qualify", "--run", "--level", "L2", "--itf", "all", expected=1)
    decision = invoke("qualify", "--show", "--level", "L2", "--itf", "all", "--json")
    assert decision["status"] == "FAILED"
    for interface in ("reg_iface", "tlul", "axi_lite"):
        assert decision["checks"][f"{interface} / Testplan TP-CDC"] == "FAIL"
        assert decision["checks"][f"{interface} / Testplan TP-L2"] == "FAIL"
    # Gate closure and Trace remain independent even after a failed qualification.
    before = snapshot_files(run)
    assert invoke("qualify", "--show", "--level", "L2", "--itf", "all", "--json")["status"] == "FAILED"
    assert snapshot_files(run) == before


def test_ethernet_rtest_acceptance_and_stale_sources(tmp_path, capsys):
    """Use actual RegGen metadata and native scenario acceptance, without running RTL."""
    import importlib.util
    import pytest

    missing = [name for name in ("hjson", "mako", "mistletoe")
               if importlib.util.find_spec(name) is None]
    if missing:
        pytest.skip("real RegGen dependencies missing: " + ", ".join(missing))
    cli, run = FlexSoCCLI(), tmp_path / "run"

    def invoke(*args):
        """Exercise the real CLI and read its structured result."""
        code = cli([*map(str, args), "--ws", str(run), "--isolated"])
        output = capsys.readouterr()
        assert code == 0, (args, output.out, output.err)
        return json.loads(output.out) if "--json" in args else None

    invoke("config", "--init", "--name", "ethernet", "--version", "1.0.0")
    settings = fixture_settings("ethernet")
    for domain in settings["clock_domains"]:
        domain.setdefault("period_ns", 10)
    (run / ".fx/settings.json").write_text(json.dumps(settings))
    invoke("config", "--validate")
    seed_fixture(run, "ethernet", "spec", "design/model", "dv/model",
                 "design/rtl/csr", "dv/rtl/functional")
    for stage in ("spec", "model", "mtest"):
        invoke(stage, "--validate")
    invoke("mtest", "--run")
    invoke("csr", "--validate")
    invoke("csr", "--py")
    invoke("csr", "--sw")
    invoke("rtest", "--setup")
    invoke("rtest", "--validate")
    export = invoke("rtest", "--export-c", "--test", "gmii_pad_1000", "--seed", "1", "--json")
    assert export["status"] == "GENERATED" and export["evidence_state"] == "CLEAN"
    from pathlib import Path
    header, source = map(Path, export["outputs"])
    assert "ethernet_write32" in source.read_text()
    import shutil
    import subprocess
    if shutil.which("cc"):
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-fsyntax-only",
                        "-I", str(run / "design/rtl/csr/sw"), str(source)], check=True, timeout=30)
    assert header.is_file()
    before = snapshot_files(run)
    result = invoke("rtest", "--show", "--json")
    assert len(result["tests"]) == 21
    assert set(result["scenarios"].values()) == {"CLEAN"}
    assert snapshot_files(run) == before
    common = run / "dv/rtl/functional/scenarios/common.py"
    common.write_text(common.read_text() + "\n# Local authored edit.\n")
    before = snapshot_files(run)
    result = invoke("rtest", "--show", "--json")
    assert set(result["scenarios"].values()) == {"STALE"}
    assert snapshot_files(run) == before
    invoke("rtest", "--setup")
    invoke("rtest", "--validate")
    assert set(invoke("rtest", "--show", "--json")["scenarios"].values()) == {"CLEAN"}
    assert not (run / "dv/rtl/functional/interfaces").exists()
