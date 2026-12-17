"""Exercise authored ASIC settings and recovered synthesis algorithms without EDA claims."""
import json

import pytest

from flexsoc.tasks.syn.algorithms import SYNTHESIS_PROFILES, SynthesisAlgorithms
from flexsoc.tasks.core.asic import external_hashes, current_external, number
from flexsoc.tasks.core.pdk.views import Technology, absolute_path
from tests.support.cli import CLIClient


@pytest.mark.parametrize("profile", SYNTHESIS_PROFILES)
def test_abc_profiles(profile):
    """Retain each authored optimization recipe and clock conversion."""
    script = SynthesisAlgorithms.abc_script(profile, 7.5)
    assert "strash" in script and "print_stats -m" in script
    if profile.startswith("delay"):
        assert "7500" in script


def test_reset_preservation(tmp_path):
    """Select reset FF identities without rewriting the native design."""
    design = {"modules": {"demo": {"cells": {"reset_ff": {"type": "$adff", "attributes": {}},
                                                   "data_ff": {"type": "$dff", "attributes": {}}}}}}
    original = json.dumps(design)
    cells = SynthesisAlgorithms.async_sequential_cells(design, "demo")
    assert cells == ("reset_ff",) and json.dumps(design) == original
    expected = SynthesisAlgorithms.preservation_selection("demo", cells)
    assert expected == "demo/reset_ff\n"
    observed = tmp_path / "selection.txt"
    observed.write_text(expected)
    SynthesisAlgorithms.verify_preservation_selection(expected, observed)
    observed.write_text("demo/data_ff\n")
    with pytest.raises(ValueError, match="differs"):
        SynthesisAlgorithms.verify_preservation_selection(expected, observed)
    with pytest.raises(ValueError, match="identity"):
        SynthesisAlgorithms.preservation_selection("demo", ("x\nselect *",))


def test_native_reset_selection_roundtrip(tmp_path):
    """Native Yosys owns selection, attribute mutation and the resulting JSON."""
    import shutil
    import subprocess
    yosys = shutil.which("yosys")
    if yosys is None:
        pytest.skip("Yosys unavailable")
    rtl = tmp_path / "demo.v"
    rtl.write_text("module demo(input clk, rst, d, output reg q, r); "
                   "always @(posedge clk or negedge rst) if(!rst) q<=0; else q<=d; "
                   "always @(posedge clk) r<=d; endmodule\n")
    gold, result = tmp_path / "gold.json", tmp_path / "result.json"
    subprocess.run([yosys, "-Q", "-p", f"read_verilog {rtl}; proc; write_json {gold}"], check=True,
                   capture_output=True, text=True)
    original = gold.read_bytes()
    design = json.loads(original)
    cells = SynthesisAlgorithms.async_sequential_cells(design, "demo")
    assert len(cells) == 1
    expected = SynthesisAlgorithms.preservation_selection("demo", cells)
    selection, observed = tmp_path / "select.txt", tmp_path / "selected.txt"
    selection.write_text(expected)
    subprocess.run([yosys, "-Q", "-p", f"read_json {gold}; select -read {selection}; "
                    "select % t:$adff t:$adffe t:$aldff t:$aldffe %u %u %u %i; "
                    f"select -assert-count 1 %; select -write {observed}; "
                    f"setattr -set keep 1; select -clear; write_json {result}"],
                   check=True, capture_output=True, text=True)
    SynthesisAlgorithms.verify_preservation_selection(expected, observed)
    assert gold.read_bytes() == original
    expected_design = design["modules"]
    expected_design["demo"]["cells"][cells[0]]["attributes"]["keep"] = "0" * 31 + "1"
    assert json.loads(result.read_text())["modules"] == expected_design


def test_external_freshness(tmp_path):
    """Detect modified or removed external source bytes without any native execution."""
    path = tmp_path / "source.lib"
    path.write_text("library (demo) {}\n")
    recorded = external_hashes([path])
    assert current_external(recorded)
    path.write_text("library (changed) {}\n")
    assert not current_external(recorded)
    path.unlink()
    assert not current_external(recorded)


@pytest.mark.parametrize("value", (True, float("nan"), float("inf"), -1, "1"))
def test_reject_invalid_numbers(value):
    """Reject nonfinite or ill-typed native configuration tokens."""
    with pytest.raises(ValueError):
        number(value, "period")


@pytest.mark.parametrize("value", ("relative.lib", "/path with space/a.lib", "/tmp/a;exit", "/tmp/a$X"))
def test_reject_unsafe_paths(value):
    """Native script paths cannot contain shell or Tcl metacharacters."""
    with pytest.raises(ValueError):
        absolute_path(value)


def test_missing_technology(tmp_path, monkeypatch):
    """A settings scaffold does not install or pretend to provide a PDK."""
    settings = Technology.defaults()
    monkeypatch.setenv("ORFS_ROOT", str(tmp_path / "missing"))
    with pytest.raises(ValueError, match="missing technology input"):
        Technology.read(settings)


def test_attempt_numbers_and_overwrite(tmp_path):
    """Preserve legacy attempts and explicitly retain a numeric attempt on request."""
    from flexsoc.tasks.syn.syn import SynRequest, SynTask
    from tests.support.cli import CLIClient

    run = tmp_path / "run"
    CLIClient().execute("config", "--init", "--name", "demo", "--ws", run, "--isolated").require()
    task = SynTask(SynRequest("run", run))
    first = task.attempt({}, {})
    assert first.name == "0001"
    (first / "old.log").write_text("old")
    legacy = first.parent / "deadbeef-legacy"
    legacy.mkdir()
    (legacy / "log").write_text("preserve")
    assert task.attempt({}, {}) == first and not (first / "old.log").exists()
    (first / "kept.log").write_text("keep")
    next_task = SynTask(SynRequest("run", run, new_attempt=True))
    second = next_task.attempt({}, {})
    assert second.name == "0002" and (first / "kept.log").exists()
    assert (legacy / "log").read_text() == "preserve"
    assert task.attempt({}, {}) == second


def test_mapped_qor_hierarchy_and_unknown_area(tmp_path):
    """Measure instantiated leaves only, and never turn missing Liberty area into zero."""
    from flexsoc.tasks.syn.qor import mapped_qor
    liberty = tmp_path / "cells.lib"
    liberty.write_text('library (test) { cell (BUF) { area : 1.5; } cell (FF) { area : 2; ff (IQ, IQN) {} } }')
    leaf = {"cells": {"a": {"type": "BUF"}, "b": {"type": "FF"}}}
    top = {"cells": {"a": {"type": "sub"}, "b": {"type": "sub"}}}
    document = {"modules": {"top": top, "sub": leaf, "unused": leaf, "BUF": {"cells": {}}}}
    result = mapped_qor(document, "top", liberty)
    assert result["cell_count"] == 4 and result["cell_area"] == 7
    assert result["cell_categories"]["sequential"] == 2
    top["cells"]["c"] = {"type": "UNMODELED"}
    result = mapped_qor(document, "top", liberty)
    assert result["coverage"] == "PARTIAL" and result["cell_area"] is None
    assert result["missing_area_cells"] == {"UNMODELED": 1} and result["known_cell_area"] == 7


def test_syn_strategy_settings(tmp_path):
    """Default to logical synthesis and accept electrical repair only by explicit selection."""
    from flexsoc.tasks.syn.syn import SynRequest, SynTask
    run = tmp_path / "run"
    CLIClient().execute("config", "--init", "--name", "demo", "--ws", run, "--isolated").require()
    task = SynTask(SynRequest("setup", run))
    task.setup()
    assert task.configuration()["strategy"] == "logical"
    assert task.configuration()["profile"] == "area3"
    # Setup must not overwrite previously authored profile settings.
    data = task.configuration()
    data["profile"] = "delay1"
    task.settings.write_text(json.dumps(data))
    task.setup()
    assert task.configuration()["profile"] == "delay1"
    data = task.configuration()
    data["strategy"] = "electrical"
    task.settings.write_text(json.dumps(data))
    assert task.configuration()["strategy"] == "electrical"
    data["strategy"] = "adaptive"
    task.settings.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="strategy must be logical or electrical"):
        task.configuration()


def test_qor_repeated_diamond_and_recursive_hierarchy(tmp_path):
    """Share leaf totals by module, while rejecting reachable hierarchy cycles."""
    from flexsoc.tasks.syn.qor import mapped_qor
    liberty = tmp_path / "cells.lib"
    liberty.write_text('library (test) { cell (BUF) { area : 1.5; } }')
    modules = {"leaf": {"cells": {"b": {"type": "BUF"}}}}
    children = ("leaf",)
    for i in range(10):
        names = (f"left{i}", f"right{i}")
        for name in names:
            modules[name] = {"cells": {f"u{j}": {"type": child} for j, child in enumerate(children)}}
        children = names
    modules["top"] = {"cells": {f"u{j}": {"type": child} for j, child in enumerate(children)}}
    result = mapped_qor({"modules": modules}, "top", liberty)
    assert result["cell_count"] == 1024 and result["cell_area"] == 1536
    modules["leaf"]["cells"]["recursive"] = {"type": "top"}
    with pytest.raises(ValueError, match="recursive mapped hierarchy"):
        mapped_qor({"modules": modules}, "top", liberty)
