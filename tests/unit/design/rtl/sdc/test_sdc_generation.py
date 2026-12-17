"""Check SDC mapping with structural Graph facts, without mocking EDA tools."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from flexsoc.tasks.config.config import ConfigTask, ConfigRequest
from flexsoc.tasks.design.rtl.sdc.sdc import SdcTask, SdcRequest


def make_graph(*ports):
    """Represent already elaborated port observations, not a fake Slang success."""
    return SimpleNamespace(top="demo", ports=ports, events=())


def make_task(tmp_path, monkeypatch):
    """Initialize real ConfigTask paths to exercise pure generation logic."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    cfg = ConfigTask(ConfigRequest("init", tmp_path / "run", {"name": "demo"}))
    cfg.run()
    return SdcTask(SdcRequest("summary", tmp_path / "run"))


def test_clock_and_unique_io_cones(tmp_path, monkeypatch):
    """Generate per-domain constraints only for structurally proven IO cones."""
    task = make_task(tmp_path, monkeypatch)
    graph = make_graph(
        {"name": "clk_a", "direction": "input", "role": "clock-candidate"},
        {"name": "clk_b", "direction": "input", "role": "clock-candidate"},
        {"name": "rst_n", "direction": "input", "role": "reset-candidate"},
        {"name": "a_i", "direction": "input", "role": "data", "io_clock_complete": True,
         "io_clock_sources": ["clk_a"]},
        {"name": "b_o", "direction": "output", "role": "data", "io_clock_complete": True,
         "io_clock_sources": ["clk_b"]},
        {"name": "mixed_i", "direction": "input", "role": "data", "io_clock_complete": True,
         "io_clock_sources": ["clk_a", "clk_b"]},
        {"name": "loose_o", "direction": "output", "role": "data", "io_clock_complete": False,
         "io_clock_sources": []},
        {"name": "gpio", "direction": "inout", "role": "data", "io_clock_complete": False,
         "io_clock_sources": []},
    )
    config = {"name": "demo", "clock_domains": [
        {"name": "a", "clock": "clk_a", "period_ns": 8.0},
        {"name": "b", "clock": "clk_b", "period_ns": 6.0}],
        "sdc_defaults": {"input_delay_ns": 1.5, "output_delay_ns": 2.0}}
    content, clocks, issues, coverage = task.generate(config, graph)
    assert "create_clock -name {clk_a} -period 8" in content
    assert "create_clock -name {clk_b} -period 6" in content
    assert "set_input_delay -clock {clk_a} -max 1.5 [get_ports {a_i}]" in content
    assert "set_output_delay -clock {clk_b} -max 2 [get_ports {b_o}]" in content
    assert "set_load 0.1 [get_ports {b_o}]" in content
    assert "set_input_delay" not in "\n".join(line for line in content.splitlines() if "rst_n" in line)
    assert "TODO: input mixed_i" in content
    assert coverage == {"top_ports": 8, "mapped_data_ports": 2,
                        "exempt_control_ports": 3, "unresolved_ports": 3,
                        "coverage": "PARTIAL"}
    assert len(issues) == 5
    assert any(item["code"] == "UNCONFIGURED_RESET" for item in issues)
    assert "set_clock_groups -asynchronous" not in content
    assert any(item["code"] == "UNKNOWN_CLOCK_RELATIONSHIP" for item in issues)
    assert "# Port  : mixed_i\n# Status: UNTIMED" in content
    assert "# Port  : loose_o\n# Status: UNTIMED" in content
    assert "# INOUT UNTIMED: gpio" in content
    assert "# Elaborated top ports : 8" in content
    assert "set_clock_uncertainty 0.4 [get_clocks {clk_a}]" in content
    assert len(clocks) == 2


def test_graph_clocks_without_config_domains(tmp_path, monkeypatch):
    """Keep a Slang-observed clock even if Config has no clock declaration."""
    task = make_task(tmp_path, monkeypatch)
    content, clocks, issues, coverage = task.generate(
        {"name": "demo"}, make_graph(
            {"name": "clock", "direction": "input", "role": "clock-candidate"},
            {"name": "value", "direction": "input", "role": "data", "io_clock_complete": True,
             "io_clock_sources": ["clock"]}))
    assert "create_clock -name {clock} -period 10" in content
    assert "set_input_delay -clock {clock} -max 1" in content
    assert {item["code"] for item in issues} == {"INFERRED_CLOCK_DEFAULT", "UNCONFIGURED_CLOCK"}
    assert coverage["unresolved_ports"] == 0
    assert clocks[0]["period_ns"] == 10


@pytest.mark.parametrize("key,value", [
    ("clock_period_ns", 0), ("input_delay_ns", -1),
    ("output_load", float("nan")), ("input_transition_ns", True)])
def test_config_rejects_invalid_sdc_defaults(tmp_path, monkeypatch, key, value):
    """Reject invalid assumptions during real Config schema validation."""
    task = make_task(tmp_path, monkeypatch)
    cfg = task.sdc.config
    data = cfg.read()
    data["sdc_defaults"] = {key: value}
    with pytest.raises(ValueError, match="invalid SDC timing value"):
        cfg.check(data)


def test_sdc_sections_and_explicit_async_clock_groups(tmp_path, monkeypatch):
    """Render one readable Jinja SDC, keeping clock exceptions explicit."""
    task = make_task(tmp_path, monkeypatch)
    graph = make_graph(
        {"name": "clk_a", "direction": "input", "role": "clock-candidate"},
        {"name": "clk_b", "direction": "input", "role": "clock-candidate"},
        {"name": "input_a", "direction": "input", "role": "data", "io_clock_complete": True,
         "io_clock_sources": ["clk_a"]},
        {"name": "output_b", "direction": "output", "role": "data", "io_clock_complete": True,
         "io_clock_sources": ["clk_b"]},
    )
    config = {"name": "demo", "clock_domains": [
        {"name": "a", "clock": "clk_a", "period_ns": 8.0},
        {"name": "b", "clock": "clk_b", "period_ns": 6.0}],
        "clock_relationships": [{"clocks": ["clk_a", "clk_b"], "relation": "asynchronous"}]}
    content, clocks, issues, coverage = task.generate(config, graph)
    for section in ("PRIMARY CLOCKS", "GENERATED CLOCKS", "CLOCK RELATIONSHIPS",
                    "CLOCK UNCERTAINTY", "RESET AND ASYNCHRONOUS CONTROLS",
                    "INPUT CONSTRAINTS", "OUTPUT CONSTRAINTS", "TIMING EXCEPTIONS",
                    "UNRESOLVED CONSTRAINTS"):
        assert section in content
    assert "set_clock_groups -asynchronous" in content
    assert "-group [get_clocks {clk_a}]" in content
    assert "-group [get_clocks {clk_b}]" in content
    assert "Add your timing exceptions here" in content
    assert "set_clock_uncertainty 0.3 [get_clocks {clk_b}]" in content
    assert "set_input_transition 0.1 [get_ports {input_a}]" in content
    assert "set_load 0.1 [get_ports {output_b}]" in content
    assert "\n\n# Port  : output_b" in content
    assert content.endswith("\n")
    assert not issues and coverage["coverage"] == "COMPLETE"
    assert len(clocks) == 2


def test_synchronous_relationship_does_not_cut_paths(tmp_path, monkeypatch):
    """Keep synchronous clocks timed rather than emitting false async groups."""
    task = make_task(tmp_path, monkeypatch)
    graph = make_graph(*({"name": name, "direction": "input", "role": "clock-candidate"}
                         for name in ("clk_a", "clk_b")))
    content, _, issues, _ = task.generate({
        "clock_domains": [{"name": name, "clock": name} for name in ("clk_a", "clk_b")],
        "clock_relationships": [{"clocks": ["clk_a", "clk_b"], "relation": "synchronous"}]}, graph)
    assert "are synchronous" in content
    assert "set_clock_groups -asynchronous" not in content
    assert not issues


@pytest.mark.parametrize("relations", [
    [{"clocks": ["clk_a", "clk_a"], "relation": "asynchronous"}],
    [{"clocks": ["clk_a", "clk_b"], "relation": "invalid"}],
    [{"clocks": ["clk_a", "unknown"], "relation": "asynchronous"}],
    [{"clocks": ["clk_a", "clk_b"], "relation": "asynchronous"},
     {"clocks": ["clk_b", "clk_a"], "relation": "synchronous"}],
])
def test_config_rejects_bad_clock_relationships(tmp_path, monkeypatch, relations):
    """Reject invalid or contradictory clock intent during Config validation."""
    task = make_task(tmp_path, monkeypatch)
    config = task.sdc.config.read()
    config["clock_domains"] = [{"name": name, "clock": name}
                               for name in ("clk_a", "clk_b")]
    config["clock_relationships"] = relations
    with pytest.raises(ValueError, match="clock relationship"):
        task.sdc.config.check(config)


def test_default_async_and_configurable_uncertainty(tmp_path, monkeypatch):
    """Default independent clock pairs to async, keeping an explicit ratio."""
    task = make_task(tmp_path, monkeypatch)
    graph = make_graph(
        {"name": "cfg_clk_i", "direction": "input", "role": "clock-candidate"},
        {"name": "dsp_clk_i", "direction": "input", "role": "clock-candidate"},
        {"name": "cfg_rst_ni", "direction": "input", "role": "reset-candidate"},
        {"name": "cfg_axi_lite_i", "direction": "input", "role": "data",
         "io_clock_complete": False, "io_clock_sources": ["cfg_clk_i"]},
        {"name": "dsp_axi_lite_o", "direction": "output", "role": "data",
         "io_clock_complete": True, "io_clock_sources": ["dsp_clk_i"]},
    )
    config = {"clock_domains": [
        {"name": "cfg", "clock": "cfg_clk_i", "reset": "cfg_rst_ni",
         "reset_polarity": "active_low", "period_ns": 8.0},
        {"name": "dsp", "clock": "dsp_clk_i", "period_ns": 4.0}],
        "sdc_defaults": {"clock_uncertainty_ratio": 0.1}}
    sdc, _, issues, checks = task.generate(config, graph)
    assert "set_clock_groups -asynchronous" not in sdc
    assert "set_clock_uncertainty 0.8 [get_clocks {cfg_clk_i}]" in sdc
    assert "set_clock_uncertainty 0.4 [get_clocks {dsp_clk_i}]" in sdc
    assert sdc.count("# Reset: cfg_rst_ni") == 1
    assert "# Control: cfg_rst_ni" not in sdc
    assert "# Port  : cfg_axi_lite_i\n# Status: UNTIMED" in sdc
    assert "# Port  : dsp_axi_lite_o\n# Status: TIMED" in sdc
    assert checks["top_ports"] == 5
    assert checks["unresolved_ports"] == 1
    assert [issue["code"] for issue in issues] == ["UNKNOWN_CLOCK_RELATIONSHIP", "UNRESOLVED_IO"]


def test_canonical_name_and_optional_mode_section(tmp_path, monkeypatch):
    """Use the top filename and leave user-specific mode assumptions commented."""
    task = make_task(tmp_path, monkeypatch)
    content, _, _, _ = task.generate({"name": "demo"}, make_graph(
        {"name": "clk", "direction": "input", "role": "clock-candidate"}))
    assert task.sdc.constraints.name == "demo.sdc"
    assert "# File      : demo.sdc" in content
    assert "OPERATING MODE (OPTIONAL)" in content
    assert "# set_case_analysis 1 [get_ports {test_mode_i}]" in content
    assert not any(line.startswith("set_case_analysis") for line in content.splitlines())
    assert "Timing exceptions never waive structural CDC/RDC findings" in content
