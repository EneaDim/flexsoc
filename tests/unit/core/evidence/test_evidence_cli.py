"""Exercise public Evidence CLI parsing and read-only presentation."""

import json

from flexsoc.interfaces.cli.main import FlexSoCCLI


def test_summary_show_json_render_empty_inventory(tmp_path, capsys):
    """Render an empty Evidence inventory without creating files."""
    cli = FlexSoCCLI()
    for options in (("--summary",), ("--show",)):
        assert cli(["evidence", "--ws", str(tmp_path), *options]) == 0
        output = capsys.readouterr().out
        assert "FlexSoC Evidence" in output and "No evidence records" in output
        assert "MISSING" not in output
    assert cli(["evidence", "--ws", str(tmp_path), "--show", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["stages"] == []
    assert not list(tmp_path.iterdir())


def test_conflicting_views_and_help_do_not_execute(tmp_path, capsys):
    """Reject invalid options and show help without touching a run."""
    cli = FlexSoCCLI()
    assert cli(["evidence", "--ws", str(tmp_path), "--show", "--summary"]) != 0
    assert cli(["evidence", "-h"]) == 0
    output = capsys.readouterr().out
    assert all(section in output for section in ("WORKFLOW", "QUICK START", "FILES / RESULTS"))
    assert not list(tmp_path.iterdir())


def test_grouped_summary_preserves_every_nonclean_record(tmp_path, capsys):
    """Use actual recorded hashes and deliberately change two records."""
    from flexsoc.tasks.core.evidence.evidence import EvidenceRequest, EvidenceTask

    prefix = "dv/rtl/functional/execution/axi_lite/"
    for index in range(8):
        path = tmp_path / f"scenario_{index}.txt"
        path.write_text("original\n")
        EvidenceTask(EvidenceRequest(tmp_path, "accept", prefix + path.stem,
                                     {path.name: path})).run()
    (tmp_path / "scenario_1.txt").write_text("modified\n")
    seal = tmp_path / ".fx/evidence" / (prefix + "scenario_2/evidence.sha256")
    seal.write_text("bad hash\n")
    cli = FlexSoCCLI()
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert cli(["evidence", "--ws", str(tmp_path), "--summary", "--plain"]) == 0
    summary = capsys.readouterr().out
    assert "1 INVALID · 1 STALE · 6 CLEAN" in summary
    assert prefix + "scenario_1" in summary and prefix + "scenario_2" in summary
    assert prefix + "scenario_0" not in summary
    assert cli(["evidence", "--ws", str(tmp_path), "--show", "--plain"]) == 0
    detailed = capsys.readouterr().out
    assert all(prefix + f"scenario_{i}" in detailed for i in range(8))
    assert cli(["evidence", "--ws", str(tmp_path), "--summary", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    observed = {r["stage"]: r["evidence_state"] for r in result["stages"]}
    assert len(observed) == 8
    assert observed[prefix + "scenario_1"] == "STALE"
    assert observed[prefix + "scenario_2"] == "INVALID"
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before
