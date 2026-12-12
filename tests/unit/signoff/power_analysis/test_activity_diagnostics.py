"""Exercise raw trace declaration diagnostics independently of native EDA."""

import pytest
from flexsoc.tasks.signoff.power_analysis.diagnostics import trace_declarations, inspect_activity

HEADER = """$date ignored $end
$scope module top $end
$scope module dut $end
$var wire 1 ! clk $end
$var wire 1 % _net_ $end
$scope module _cell_ $end
$var wire 1 % A $end
$var wire
 1 # Y $end
$upscope $end
$scope module unrelated $end
$var wire 1 @ signal $end
$upscope $end
$upscope $end
$scope module other $end
$var wire 1 ^ ignore $end
$upscope $end
$upscope $end
$enddefinitions $end
#0
"""


def test_exact_header_counts(tmp_path):
    """Count aliases once, and do not equate name matches with pin annotation."""
    wave = tmp_path / "wave.vcd"
    wave.write_text(HEADER)
    observed = trace_declarations(wave, "top/dut", {"_cell_", "_missing_"})
    assert observed["root_declarations"] == 2
    assert observed["descendant_declarations"] == 3
    assert observed["unique_value_codes"] == 4
    assert observed["descendant_scopes"] == 2
    assert observed["underscore_declarations"] == 1
    assert observed["leaf_instances_with_declarations"] == 1
    assert observed["leaf_declarations"] == 2
    assert observed["underscore_leaf_instances"] == 2
    assert observed["unmatched_examples"] == ["_missing_"]
    with pytest.raises(ValueError, match="unique"):
        trace_declarations(wave, "other/dut", set())
    wave.write_text(HEADER.replace("$enddefinitions $end", ""))
    with pytest.raises(ValueError):
        trace_declarations(wave, "top/dut", set())


def test_recorded_trace_reference(tmp_path):
    """Use the power report's trace, not an arbitrary newest GLS attempt."""
    wave = tmp_path / "wave.vcd"
    wave.write_text(HEADER)
    report = tmp_path / "power.rpt"
    report.write_text(f"activity_file={wave}\nactivity_scope=top/dut\n")
    cells = tmp_path / "instance_power.rpt"
    cells.write_text("1 1 0 2 _cell_\n1 1 0 2 _missing_\n")
    details = {"report": str(report), "instance_report": str(cells)}
    before = {p: p.read_bytes() for p in (wave, report, cells)}
    observed = inspect_activity(tmp_path, details)
    assert observed["status"] == "OBSERVED" and observed["wave"] == str(wave)
    assert observed["reported_leaf_instances"] == 2
    assert before == {p: p.read_bytes() for p in before}
    report.write_text("activity_file=/outside/wave.vcd\nactivity_scope=top/dut\n")
    assert inspect_activity(tmp_path, details)["status"] == "UNAVAILABLE"
    report.write_text(f"activity_file={wave}\nactivity_scope=top/dut\nactivity_scope=other\n")
    assert inspect_activity(tmp_path, details)["status"] == "UNAVAILABLE"


def test_power_show_without_record(tmp_path, monkeypatch, capsys):
    """The actual CLI reader still works on a fresh workspace without a trace."""
    import json
    from flexsoc.interfaces.cli.main import FlexSoCCLI

    monkeypatch.setenv("FLEXSOC_WS", str(tmp_path / "run"))
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--name", "demo", "--isolated"]) == 0
    capsys.readouterr()
    assert cli(["power_analysis", "--show", "--itf", "tlul", "--isolated", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "NOT_RUN" and "observed_activity" not in result
