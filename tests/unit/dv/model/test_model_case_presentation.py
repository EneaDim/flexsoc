"""Verify user-facing model testcase names remain readable and unambiguous."""

import json

import pytest

from flexsoc.interfaces.cli.dv.model.rendering import ModelTestsRenderer
from flexsoc.tasks.dv.model.tests import ModelTestsResult


def test_binary_parameter_name_is_safe_in_show_and_preserved_in_json(tmp_path):
    """Display a printable short label without losing the report's full case ID."""
    case = "test_crc[" + "\\x00\\x01" * 90 + "]"
    result = ModelTestsResult(
        status="PASS", changed=False, run_dir=tmp_path,
        summary=tmp_path / "summary.json", cases={case: "PASS"}, runners={"python": 0},
        freshness="CLEAN", integrity="VERIFIED",
        evidence_path=tmp_path / "evidence.json", changes={},
    )
    renderer = ModelTestsRenderer()
    shown = renderer.render(result, "show", False)
    assert case not in shown
    assert "test_crc[" in shown
    assert "PASS" in shown
    assert "... [" in shown
    assert "\\x00" in shown
    structured = json.loads(renderer.render(result, "show", True))
    assert structured["cases"] == {case: "PASS"}


def test_control_characters_are_escaped_in_show(tmp_path):
    """Terminal rows must not contain raw line breaks from pytest testcase IDs."""
    name = "test_case[bad\n\r\x1bbyte]"
    result = ModelTestsResult(
        status="PASS", changed=False, run_dir=tmp_path,
        summary=tmp_path / "summary.json", cases={name: "PASS"}, runners={"python": 0},
        freshness="CLEAN", integrity="VERIFIED",
        evidence_path=tmp_path / "evidence.json", changes={},
    )
    rendered = ModelTestsRenderer().render(result, "show", False)
    assert "bad\\n\\r\\x1bbyte" in rendered
    assert "\x1b" not in rendered


@pytest.mark.parametrize("color", (False, True))
def test_multiline_source_paths_and_trace_counts(tmp_path, monkeypatch, color):
    """Keep summaries compact and full source/gap details in Show and JSON."""
    from flexsoc.interfaces.cli import output
    from flexsoc.interfaces.cli.core.trace.rendering import TraceRenderer
    from flexsoc.tasks.core.trace.trace import TraceResult

    monkeypatch.setattr(output.sys.stdout, "isatty", lambda: color)
    monkeypatch.setattr(output.shutil, "get_terminal_size", lambda fallback: __import__("os").terminal_size((160, 24)))
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm")
    from rich.text import Text
    paths = (tmp_path / "dv/model/scenarios/common.py", tmp_path / "dv/model/scenarios/smoke.py")
    result = ModelTestsResult("PASS", False, tmp_path, tmp_path / "summary.json", {}, {},
                             "CLEAN", "VERIFIED", tmp_path / "evidence.json", {}, sources=paths)
    renderer = ModelTestsRenderer()
    summary = Text.from_ansi(renderer.render(result, "summary", False)).plain
    assert "Test sources" in summary and "common.py" not in summary and "smoke.py" not in summary
    rendered = Text.from_ansi(renderer.render(result, "show", False)).plain
    lines = rendered.splitlines()
    assert any("dv/model/scenarios/common.py" in line for line in lines)
    assert any("dv/model/scenarios/smoke.py" in line for line in lines)
    assert not any("common.py" in line and "smoke.py" in line for line in lines)
    assert json.loads(renderer.render(result, "summary", True))["sources"] == [str(path) for path in paths]
    for unmapped in ((), ("first", "second")):
        trace = TraceResult("READ", tmp_path, tmp_path / "summary.json", (), unmapped, "CLEAN", "VERIFIED")
        trace_renderer = TraceRenderer()
        shown = Text.from_ansi(trace_renderer.render(trace, "summary", False)).plain
        assert "[]" not in shown and "Unmapped" in shown
        assert all(item not in shown for item in unmapped)
        detailed = Text.from_ansi(trace_renderer.render(trace, "show", False)).plain
        assert all(item in detailed for item in unmapped)
        assert json.loads(trace_renderer.render(trace, "summary", True))["unmapped"] == list(unmapped)
