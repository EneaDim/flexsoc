"""Public RTL lint CLI preflight and read-only behavior tests."""
from __future__ import annotations
from tests.support.paths import REPOSITORY as TEST_REPOSITORY

import json
from pathlib import Path

from flexsoc.interfaces.cli.dv.rtl.lint.command import LintCLI


def test_cli_requires_a_real_accepted_filelist(tmp_path, capsys):
    """Use the public API/Executor/Task path; do not auto-create RTL inputs."""
    run = tmp_path / "run"
    settings = run / ".flexsoc/settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"name": "demo", "version": "1.0.0"}))
    repo = TEST_REPOSITORY
    command = ["--project-root", str(repo), "--ws", str(run), "--itf", "reg_iface"]
    assert LintCLI.run(["--run", *command]) != 0
    assert not (run / "dv").exists()
    assert LintCLI.run(["--show", *command, "--tool", "slang"]) == 0
    assert "NOT_RUN" in capsys.readouterr().out


def test_cli_catalog_and_help_do_not_need_eda(tmp_path, capsys):
    """The catalog is readable offline and carries native warning spellings."""
    assert LintCLI.run(["-h"]) == 0
    assert LintCLI.run(["catalog", "--tool", "slang", "--priority", "P0", "--json"]) == 0
    output = capsys.readouterr().out
    assert "-Weverything" in output
    assert '"code": "inferred-latch"' in output


def test_native_lint_reporting(tmp_path, capsys):
    """Use a real Slang closure and verify aggregated lint progress and raw evidence."""
    import shutil
    import pytest
    from flexsoc.interfaces.cli.main import FlexSoCCLI

    if shutil.which("slang") is None:
        pytest.skip("Slang unavailable")
    run = tmp_path / "run"
    repo = TEST_REPOSITORY
    cli = FlexSoCCLI()
    common = ["--ws", str(run), "--project-root", str(repo), "--itf", "reg_iface", "--isolated"]
    assert cli(["config", "--init", "--name", "demo", "--ws", str(run), "--isolated"]) == 0
    variant = run / "design/rtl/interfaces/reg_iface"
    variant.mkdir(parents=True)
    (variant / "demo.sv").write_text("module demo(input logic d_i, output logic d_o); engine u_engine(.d_i, .d_o); endmodule\n")
    (variant / "engine.sv").write_text("module engine(input logic d_i, output logic d_o); assign d_o = d_i; endmodule\n")
    assert cli(["flist", "--run", *common]) == 0
    capsys.readouterr()
    assert cli(["lint", "--run", "--tool", "slang", "--plain", *common]) == 0
    output = capsys.readouterr()
    assert output.err.count("slang / reg_iface: PASS; calls=1/1") == 1
    assert "findings=" in output.err
    summary = run / "dv/rtl/lint/reg_iface/slang/summary.json"
    old = summary.read_bytes()
    assert cli(["lint", "--validate", "--tool", "slang", *common]) == 0
    assert summary.read_bytes() == old
    capsys.readouterr()
    assert cli(["lint", "--run", "--tool", "slang", "--json", *common]) == 0
    output = capsys.readouterr()
    assert json.loads(output.out)["tools"][0]["status"] == "PASS" and not output.err
    for path in (run / ".flexsoc/logs").glob("lint-*-metrics.json"):
        events = json.loads(path.read_text())["processes"]
        assert len(events) == 1 and events[0]["returncode"] == 0
        assert events[0]["batch"] == "slang / reg_iface"


def test_native_verible_findings_are_not_execution_failure(tmp_path, capsys):
    """Analyze real files with style violations and retain exit 1 without red process failures."""
    import shutil
    import pytest
    from flexsoc.interfaces.cli.main import FlexSoCCLI

    missing = [tool for tool in ("slang", "verible-verilog-lint") if shutil.which(tool) is None]
    if missing:
        pytest.skip("Missing native tools: " + ", ".join(missing))
    repo = TEST_REPOSITORY
    run = tmp_path / "run"
    cli = FlexSoCCLI()
    common = ["--ws", str(run), "--project-root", str(repo), "--itf", "reg_iface", "--isolated"]
    assert cli(["config", "--init", "--name", "demo", "--ws", str(run), "--isolated"]) == 0
    variant = run / "design/rtl/interfaces/reg_iface"
    variant.mkdir(parents=True)
    (variant / "demo.sv").write_text("module demo(input logic d_i, output logic d_o); engine u_engine(.d_i, .d_o); endmodule\n// " + "x" * 160 + "\n")
    (variant / "engine.sv").write_text("module engine(input logic d_i, output logic d_o); assign d_o = d_i; endmodule\n// " + "x" * 160 + "\n")
    assert cli(["flist", "--run", *common]) == 0
    capsys.readouterr()
    assert cli(["lint", "--run", "--tool", "verible-lint", "--plain", *common]) == 0
    output = capsys.readouterr()
    assert output.err.count("verible-lint / reg_iface: PASS; calls=2/2") == 1
    assert "exit=1" not in output.err and "FAILED" not in output.err
    record = json.loads((run / "dv/rtl/lint/reg_iface/verible-lint/summary.json").read_text())["tool"]
    assert record["status"] == "PASS" and record["returncode"] == 1 and record["diagnostics"]
    metrics, = (run / ".flexsoc/logs").glob("lint-*-metrics.json")
    events = json.loads(metrics.read_text())["processes"]
    assert len(events) == 2 and any(event["returncode"] == 1 for event in events)
    logs = list((run / ".flexsoc/logs").glob("*-lint-*.log"))
    assert logs and any("Exit code: 1" in path.read_text() for path in logs)


def test_native_lint_preserves_independent_tool_evidence(tmp_path, capsys):
    """Sequential native analyzers retain independent status, integrity and freshness."""
    import shutil
    import pytest
    from flexsoc.interfaces.cli.main import FlexSoCCLI
    from flexsoc.tasks.core.evidence.store import EvidenceStore

    missing = [tool for tool in ("slang", "verible-verilog-lint") if shutil.which(tool) is None]
    if missing:
        pytest.skip("Missing native tools: " + ", ".join(missing))
    repo = TEST_REPOSITORY
    run = tmp_path / "run"
    cli = FlexSoCCLI()
    common = ["--ws", str(run), "--project-root", str(repo), "--itf", "reg_iface", "--isolated"]
    assert cli(["config", "--init", "--name", "demo", "--ws", str(run), "--isolated"]) == 0
    variant = run / "design/rtl/interfaces/reg_iface"
    variant.mkdir(parents=True)
    top = variant / "demo.sv"
    top.write_text("module demo(input logic d_i, output logic d_o); assign d_o = d_i; endmodule\n")
    assert cli(["flist", "--run", *common]) == 0
    assert cli(["lint", "--run", "--tool", "slang", *common]) == 0
    assert cli(["lint", "--validate", *common]) == 0
    evidence = EvidenceStore(run)
    base = "dv/rtl/lint/reg_iface"
    slang = evidence.inspect_one(base + "/slang")
    before = slang.record.read_bytes()
    assert cli(["lint", "--run", "--tool", "verible-lint", *common]) == 0
    assert slang.record.read_bytes() == before
    assert cli(["lint", "--validate", *common]) == 0
    capsys.readouterr()
    assert cli(["lint", "--summary", "--json", *common]) == 0
    states = {row["tool"]: row["status"] for row in json.loads(capsys.readouterr().out)["tools"]}
    assert states == {"slang": "PASS", "verilator": "NOT_RUN", "verible-syntax": "NOT_RUN", "verible-lint": "PASS"}
    log = run / base / "slang/tool.log"
    saved = log.read_bytes()
    log.write_bytes(saved + b"\nchanged\n")
    assert cli(["lint", "--validate", "--tool", "slang", *common]) != 0
    assert cli(["lint", "--validate", "--tool", "verible-lint", *common]) == 0
    log.write_bytes(saved)
    top.write_text(top.read_text() + "// authored change\n")
    capsys.readouterr()
    assert cli(["lint", "--summary", "--json", *common]) == 0
    states = {row["tool"]: row["status"] for row in json.loads(capsys.readouterr().out)["tools"]}
    assert states["slang"] == states["verible-lint"] == "STALE"


def test_historical_lint_tools_remain_independent(tmp_path):
    """Inspect the actual published tool scope and isolate a damaged native log."""
    from flexsoc.tasks.core.evidence.store import EvidenceStore
    from flexsoc.tasks.core.package.release import Release
    from tests.support.cli import CLIClient

    repo = TEST_REPOSITORY
    release = Release(repo / "hw/ips/uart/1.0.0")
    stage = "design/rtl/flist/tlul"
    run = tmp_path / "run"
    record = f".flexsoc/evidence/{stage}/evidence.json"
    release.materialize(run, {record, str(Path(record).with_suffix(".sha256"))})
    data = json.loads((run / record).read_text())
    paths = {*data["inputs"], *data["outputs"]}
    base = "dv/rtl/lint/tlul"
    # Schema-3 releases may contain independent tool Evidence instead of the
    # historical interface summary. Restore the complete published lint scope.
    paths.update(name for name in release.manifest["files"] if
                 name.startswith((base + "/", ".flexsoc/evidence/" + base + "/")))
    release.materialize(run, paths)
    entry = EvidenceStore(run).inspect_one(stage)
    assert (entry.state, entry.freshness, entry.integrity) == ("RECORDED", "CLEAN", "VERIFIED")

    tools = ("slang", "verilator", "verible-syntax", "verible-lint")
    folder = run / base
    historical = folder / "summary.json"
    recorded = json.loads(historical.read_text())["tools"] if historical.is_file() else {}
    expected = {}
    for tool in tools:
        summary = folder / tool / "summary.json"
        item = json.loads(summary.read_text())["tool"] if summary.is_file() else recorded.get(tool)
        expected[tool] = item["status"] if item else "NOT_RUN"
    # L2 requires Slang, not the optional tools. An unexecuted optional tool
    # must remain NOT_RUN; a recorded optional result must remain truthful.
    assert expected["slang"] == "PASS"
    assert set(expected.values()) <= {"PASS", "FAIL", "NOT_RUN"}
    cli = CLIClient()
    args = ("lint", "--summary", "--json", "--tool", "all", "--itf", "tlul",
            "--ws", run, "--project-root", repo, "--isolated")
    before = cli.execute(*args).require().json()["tools"]
    assert {row["tool"]: row["status"] for row in before} == expected

    log = folder / "slang/tool.log"
    log.write_bytes(log.read_bytes() + b"\nchanged\n")
    after = cli.execute(*args).require().json()["tools"]
    expected["slang"] = "CORRUPT"
    assert {row["tool"]: row["status"] for row in after} == expected
