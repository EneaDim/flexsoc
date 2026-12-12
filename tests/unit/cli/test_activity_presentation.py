"""Verify one semantic activity vocabulary and the compact terminal layout."""

from io import StringIO
import sys

import pytest
from rich.console import Console

from flexsoc.interfaces.cli.activity import (STAGE_NAMES, native_activity,
                                               operation_name, process_label, task_label)
from flexsoc.interfaces.cli.main import COMMANDS
from flexsoc.interfaces.cli.output import GREEN, RED, LiveActivity


def test_catalogue_covers_public_lifecycle():
    """Every public command has a shared engineering display name."""
    assert set(COMMANDS) <= STAGE_NAMES.keys()
    for stage in COMMANDS:
        assert operation_name(stage, "run")
        assert operation_name(stage, "validate").startswith("Validate ")
    assert task_label("RTLTask", "rtl / tlul", "top") == "Generate RTL integration top"
    assert task_label("CSRTask", "csr", "export rdl") == "Export CSR SystemRDL"
    assert task_label("QualifyTask", "qualify / L2 / tlul", "run") == "Evaluate qualification gates"
    assert task_label("SignoffTask", "fusion / post_syn / tlul", "run") == "Timing and power correlation"
    assert task_label("04/16  Floorplan", "impl / tlul", "run") == "04/16  Floorplan"


@pytest.mark.parametrize(("argv", "phase", "context", "action", "expected"), [
    ((sys.executable, "-B", "-m", "pytest", "test_secret.py"), None, "mtest", "run",
     ("Model verification", "Python · pytest")),
    ((sys.executable, "-c", "private expression -m pytest"), None, "", "run",
     ("Process execution", "Python")),
    (("python3.11", "-X", "dev", "-B", "-m", "pytest"), None, "mtest", "run",
     ("Model verification", "Python · pytest")),
    (("python3", "script.py", "-m", "pytest"), None, "csr", "rtl",
     ("Generate CSR RTL", "Python · RegGen")),
    (("yosys", "-s", "synth.ys"), "Technology mapping", "syn / tlul", "run",
     ("Technology mapping", "Yosys + ABC")),
    (("sta", "sta.tcl"), "Timing — typical", "sta / post_syn", "run",
     ("Static timing analysis — typical", "OpenSTA")),
    (("make", "SIM=verilator"), "Gate simulation / smoke", "gls", "run",
     ("Gate-level simulation / smoke", "Make · Verilator + Cocotb")),
    (("make", "2_1_floorplan"), "02/16  Floorplan", "impl", "run",
     ("02/16  Floorplan", "Make · ORFS")),
    (("timeout", "--kill-after=5s", "300s", "eqy"), "Equivalence proof", "eqy", "run",
     ("Equivalence proof", "EQY")),
    (("yosys", "-Q", "-T", "-p", "help read_slang"), None, "formal", "run",
     ("Check Slang frontend availability", "Yosys")),
    (("future-eda", "-s", "private-file.tcl"), "Backend-owned phase", "syn", "run",
     ("Backend-owned phase", "future-eda")),
])
def test_actual_activity_names(argv, phase, context, action, expected):
    """Use explicit phases, real selectors and engine names rather than arbitrary flags."""
    assert native_activity(argv, phase, context, action) == expected


def test_unknown_python_and_tools_do_not_expose_args():
    """Do not interpret script paths, arbitrary commands or private arguments as titles."""
    assert process_label(("python3", "-B", "private.py", "-m", "pytest")) == "Python"
    assert process_label(("/opt/tools/newsta", "--secret-option")) == "newsta"


@pytest.mark.parametrize("width", [52, 100, 160])
def test_activity_layout(width):
    """Render actual Rich blocks with secondary lines and right-aligned measured time."""
    import time

    stream = StringIO()
    display = LiveActivity(stream, "syn / tlul")
    display.console = Console(file=stream, width=width, force_terminal=False)
    display.current = ("Technology mapping", "Yosys + ABC", "syn/logs/synth.log", None,
                       time.monotonic() - 70)
    display.console.print(display.render())
    output = stream.getvalue()
    lines = output.splitlines()
    operation = next(line for line in lines if "Technology mapping" in line)
    assert operation.rstrip().endswith("01:10")
    assert len(operation.rstrip()) <= min(width, 96)
    assert "Yosys + ABC" not in operation
    assert any(line.startswith("  Yosys + ABC") for line in lines)
    assert any(line.startswith("  Log: syn/logs/synth.log") for line in lines)
    assert "\n\n" in output
    stream.seek(0)
    stream.truncate()
    display.completed("Technology mapping", 17.1, GREEN, tool="Yosys + ABC")
    display.completed("Static timing analysis", 1.2, RED, tool="OpenSTA", detail="exit=1")
    output = stream.getvalue()
    assert "17.10 s" in output and "1.20 s" in output
    assert "\n\n" in output and "exit=1" in output
    assert "Technology mapping  ·  Yosys" not in output


def test_asic_reference_section_keeps_distinct_files(tmp_path, capsys):
    """Coalesce duplicated references without losing any distinct artifact or report."""
    from flexsoc.interfaces.cli.asic import render_qor

    render_qor("syn", {"qor_metrics": {"cell_count": 5},
                       "artifacts": {"qor": str(tmp_path / "qor.json"),
                                     "netlist": str(tmp_path / "top.v")},
                       "qor": str(tmp_path / "qor.json"),
                       "report": str(tmp_path / "mapping.rpt"),
                       "attempt": str(tmp_path / "attempts/0001")},
               show=False, root=tmp_path)
    result = capsys.readouterr().out
    assert result.count("Artifacts and reports") == 1
    assert result.count("qor.json") == 1
    assert "top.v" in result and "mapping.rpt" in result and "attempts/0001" in result
    assert str(tmp_path) not in result
