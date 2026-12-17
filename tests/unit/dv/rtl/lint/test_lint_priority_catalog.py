"""Contract tests for the editable, native-code RTL lint priority policy."""
from __future__ import annotations

import json

import pytest

from flexsoc.tasks.design.rtl.lint.priority import POLICY_PATH, classify, read_policy
from flexsoc.tasks.design.rtl.lint.catalog import inspect_rows
from flexsoc.interfaces.cli.dv.rtl.lint.rendering import render_lint
from flexsoc.tasks.dv.rtl.lint.lint import LintResult, LintBackend


def test_warning_policy_has_unique_native_codes_and_four_priorities():
    """Every tracked vendor code has one editable review priority."""
    doc = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    policy = read_policy()
    assert set(doc["tools"]) == {"slang", "verilator", "verible-lint"}
    assert all(policy["tools"][tool] for tool in doc["tools"])
    for tool, groups in doc["tools"].items():
        assert list(groups) == ["P0", "P1", "P2", "P3"]
        assert all(codes == sorted(codes) for codes in groups.values())
        assert all(len(codes) == len(set(codes)) for codes in groups.values())
        codes = [code.upper() for entries in groups.values() for code in entries]
        assert len(codes) == len(set(codes)), tool
    assert any(row["code"].islower() for row in inspect_rows("slang"))
    assert all(row["code"].isupper() for row in inspect_rows("verilator"))


def test_duplicate_malformed_or_nonnative_codes_rejected(tmp_path):
    """Reject duplicated codes and incorrect native spelling before execution."""
    doc = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    doc["tools"]["slang"]["P2"].append(doc["tools"]["slang"]["P0"][0])
    path = tmp_path / "priority.json"
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="duplicate"):
        read_policy(path)
    doc["tools"]["slang"]["P2"].pop()
    doc["tools"]["slang"]["P2"].append("WRONG_CASE")
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="noncanonical"):
        read_policy(path)


def test_native_code_matching_and_unmapped_fallback():
    """Keep errors P0 and never discard unknown or case-varied codes."""
    policy = read_policy()
    assert classify("slang", "-Winferred-latch", "warning", policy) == "P0"
    assert classify("verilator", "LATCH", "warning", policy) == policy["tools"]["verilator"]["LATCH"]
    assert classify("slang", "future-new-warning", "warning", policy) == "P2"
    assert classify("verilator", "future-new-warning", "error", policy) == "P0"


def test_changing_warning_priority_changes_classification(tmp_path):
    """Moving a native warning between JSON groups changes its review priority."""
    document = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    code = document["tools"]["slang"]["P0"][0]
    document["tools"]["slang"]["P0"].remove(code)
    document["tools"]["slang"]["P3"].append(code)
    edited = tmp_path / "lint-priorities.json"
    edited.write_text(json.dumps(document), encoding="utf-8")
    assert classify("slang", code, "warning", read_policy(edited)) == "P3"
    assert classify("slang", code, "error", read_policy(edited)) == "P0"


def test_show_keeps_complete_path_and_original_diagnostic(tmp_path):
    """Render a warning and its unsplit absolute path without a Rich grid."""
    location = str(tmp_path / ("very-long-source-path-" * 5 + ".sv"))
    diag = {"tool": "slang", "interface": "reg_iface", "owner": "ip",
            "priority": "P1", "code": "width-trunc", "message": "Truncated assignment",
            "file": location, "line": 77, "column": 13}
    rec = {"tool": "slang", "interface": "reg_iface", "status": "PASS",
           "counts": {"P0": 0, "P1": 1, "P2": 0, "P3": 0}}
    result = LintResult("demo", "show", tmp_path, (rec,), (diag,),
                        {"interface": "reg_iface", "tool": "slang", "priority": "all", "owner": "all"})
    output = render_lint(result, show=True, plain=True)
    assert f"{location}:77:13" in output
    assert "width-trunc" in output
    assert "Truncated assignment" in output


def test_imported_rtl_ownership(tmp_path):
    """Distinguish copied shared primitives from integration and packaged IP RTL."""
    project, run = tmp_path / "project", tmp_path / "run"
    for path, owner in (("design/rtl/dependencies/shared/vendor/pulp/axi/src/axi_pkg.sv", "common"),
                        ("design/rtl/dependencies/shared/hw/ips/prim_opentitan/prim_buf.sv", "common"),
                        ("design/rtl/dependencies/packages/gpio/1.0.0/design/rtl/gpio.sv", "ip"),
                        ("design/rtl/interfaces/axi_lite/xbar/xbar_main.sv", "ip")):
        assert LintBackend.ownership(str(run / path), project, run) == owner


def test_normalization_resolves_source_once(tmp_path, monkeypatch):
    project, run = tmp_path / "project", tmp_path / "run"
    project.mkdir()
    run.mkdir()
    backend = LintBackend("demo")
    original = backend.absolute_source
    calls = []
    def resolve(file, project, run):
        calls.append(file)
        return original(file, project, run)
    monkeypatch.setattr(backend, "absolute_source", resolve)
    for file in ("", "file:", "file://" + str(run / "rtl.sv"), "unknown.sv"):
        row = backend._entry("slang", file, 1, 2, "inferred-latch", "warning", "message", project, run)
        assert row["file"] == backend._file(file, project, run)
        assert row["owner"] == backend.ownership(file, project, run)
    assert len(calls) == 4
