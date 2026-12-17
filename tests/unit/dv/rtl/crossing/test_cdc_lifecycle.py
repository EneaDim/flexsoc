"""Exercise the real CLI and read-only lifecycle with no fabricated EDA output."""
import json
from flexsoc.interfaces.cli.main import FlexSoCCLI


def test_missing_graph(tmp_path, capsys):
    """Reject production without Graph and keep inspection read-only."""
    run = tmp_path / "run"
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--ws", str(run), "--name", "demo"]) == 0
    capsys.readouterr()
    for scope in ("cdc", "rdc"):
        before = {p: p.read_bytes() for p in run.rglob("*") if p.is_file()}
        assert cli([scope, "--summary", "--ws", str(run), "--json"]) == 0
        data = json.loads(capsys.readouterr().out)
        assert data["technical_status"] == "NOT_RUN"
        assert data["upstream"] == "MISSING"
        assert cli([scope, "--validate", "--ws", str(run), "--json"]) == 1
        capsys.readouterr()
        # A failed command may retain its transcript, never technical Evidence.
        logs = run / ".fx/logs"
        assert {p: p.read_bytes() for p in run.rglob("*")
                if p.is_file() and not p.is_relative_to(logs)} == {
                    p: value for p, value in before.items() if not p.is_relative_to(logs)}
        assert cli([scope, "--run", "--ws", str(run)]) == 1
        assert not (run / "dv/rtl" / scope).exists()
        capsys.readouterr()


def test_check_filter_usage(capsys):
    """Reject incompatible operations at the public CLI without running tools."""
    cli = FlexSoCCLI()
    for scope in ("cdc", "rdc"):
        for action in ("--summary", "--show", "--run"):
            assert cli([scope, action, "--debug", f"{scope.upper()}-004", "--isolated"]) == 2
            assert "select one action" in capsys.readouterr().err
        assert cli([scope, "--docs", "--debug", f"{scope.upper()}-099", "--isolated"]) == 2
        assert "invalid" in capsys.readouterr().err


def test_review_cli_requires_explicit_scope_and_metadata(tmp_path, capsys):
    """Reject missing targets, messages and technical results through the public CLI."""
    run = tmp_path / "run"
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--ws", str(run), "--name", "demo", "--isolated"]) == 0
    capsys.readouterr()
    for scope in ("cdc", "rdc"):
        common = ["--ws", str(run), "--isolated"]
        for args in (["--accept", "all"], ["--accept", "all", "-m", " "],
                     ["--accept", "bad", "-m", "test"], ["--accept", "all", "--revoke", "all", "-m", "test"],
                     ["--summary", "-m", "test"], ["--docs", "--require-closed"]):
            assert cli([scope, *args, *common]) == 2
            capsys.readouterr()
        assert cli([scope, "--summary", "--json", *common]) == 0
        assert json.loads(capsys.readouterr().out)["review"]["status"] == "NOT_RUN"
        assert cli([scope, "--summary", "--require-closed", "--json", *common]) == 1
        capsys.readouterr()
        assert cli([scope, "--accept", "all", "-m", "test", *common]) == 1
        assert "CLEAN, VERIFIED" in capsys.readouterr().err
        assert not (run / "dv/rtl" / scope).exists()
        assert cli([scope, "--debug", f"{scope.upper()}-009-F001", *common]) == 1
        assert "unknown recorded" in capsys.readouterr().err
        assert cli([scope, "-h"]) == 0
        help_text = capsys.readouterr().out
        assert "--message" in help_text and "--debug" in help_text and "--docs" in help_text
        assert "--review-all" not in help_text


def test_docs_without_workspace(tmp_path, monkeypatch, capsys):
    """Expose every rule without a workspace or EDA prerequisite, with no writes."""
    monkeypatch.chdir(tmp_path)
    cli = FlexSoCCLI()
    for scope in ("cdc", "rdc"):
        assert cli([scope, "--docs", "--json", "--isolated"]) == 0
        data = json.loads(capsys.readouterr().out)
        assert data["status"] == "DOCUMENTED" and data["summary"] is None
        expected_ids = [f"{scope.upper()}-{i:03d}" for i in range(1, 19)
                        if scope != "cdc" or i != 17]
        assert [r["id"] for r in data["details"]["rules"]] == expected_ids
        assert cli([scope, "--docs", "--debug", f"{scope.upper()}-009", "--json", "--isolated"]) == 0
        rules = json.loads(capsys.readouterr().out)["details"]["rules"]
        assert len(rules) == 1 and rules[0]["id"] == f"{scope.upper()}-009" and rules[0]["purpose"]
    assert not list(tmp_path.iterdir())


def test_decode_summary_preserves_coordinates_and_other_fields():
    """Sealed JSON retains full value semantics while sharing repeated coordinates."""
    from flexsoc.tasks.dv.rtl.crossing.records import decode_summary

    ref = {"signal": "top.q", "role": "assignment", "file": "a.sv", "line": 4,
           "end_line": None, "column": 3, "end_column": None}
    other = {**ref, "signal": "top.r"}
    malformed = {**ref, "line": [4]}
    payload = {"findings": [{"locations": [ref, other]}, {"locations": [ref, malformed]}]}
    raw = json.dumps(payload).encode()
    result = decode_summary(raw)
    assert result == json.loads(raw)
    first, second = result["findings"]
    assert first["locations"][0] is second["locations"][0]
    assert first["locations"][0] is not first["locations"][1]
