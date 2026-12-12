"""Check dashboard scope, portable links and read-only stage inspection."""
import json
from pathlib import Path

import pytest

from flexsoc.interfaces.cli.main import FlexSoCCLI
from flexsoc.reporting.__main__ import main
from flexsoc.reporting.dashboard import dashboard
from flexsoc.reporting.core import report


def test_dashboard_real_readers(tmp_path):
    """Produce a full snapshot of a configured workspace without modifying it."""
    workspace = tmp_path / "ws"
    output = tmp_path / "review"
    assert FlexSoCCLI()(["config", "--init", "--name", "probe", "--ws", str(workspace), "--isolated"]) == 0
    before = {p.relative_to(workspace): p.read_bytes() for p in workspace.rglob('*') if p.is_file()}
    assert main(["dashboard", "--workspace", str(workspace), "--itf", "tlul", "--test", "smoke",
                 "--test", "tracking", "--output", str(output)]) == 0
    data = json.loads((output / "report.json").read_text())
    entries = data["sections"][0]["entries"]
    assert len(entries) == 17
    assert not data["states"]
    assert all((output / e["path"]).is_file() for e in entries)
    assert (output / "fusion/tracking/report.json").is_file()
    assert (output / "vectors/report.json").is_file()
    qual = json.loads((output / "qualification/report.json").read_text())
    rows = qual["sections"][0]["rows"]
    assert all(r["status"] == "NOT_RUN" for r in rows)
    assert [(r["scope"], r["workload"]) for r in rows if r["level"] == "L3"] == [("tlul", "smoke"), ("tlul", "tracking")]
    assert before == {p.relative_to(workspace): p.read_bytes() for p in workspace.rglob('*') if p.is_file()}


def test_dashboard_reader_failure_and_unsafe_names(tmp_path):
    """Keep a diagnostic bundle on reader failure; reject escaping paths before writes."""
    def collect(stage, *_):
        if stage == "sta":
            raise ValueError("reader unavailable")
        return report(stage, stage, {"status": "NOT_RUN"}, [])

    output = tmp_path / "review"
    with pytest.raises(ValueError, match="safe Scenario"):
        dashboard(output, tmp_path, Path.cwd(), "tlul", "post_syn", ("../bad",), None, collect)
    assert not output.exists()
    assert dashboard(output, tmp_path, Path.cwd(), "tlul", "post_syn", ("smoke",), None, collect) == 1
    assert json.loads((output / "sta/report.json").read_text())["states"]["status"] == "UNAVAILABLE"
