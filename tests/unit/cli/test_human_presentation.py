"""Exercise semantic sections and shared human rendering without EDA tools."""
import json

from flexsoc.interfaces.cli.config.rendering import ConfigRenderer
from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.config.config import ConfigResult


def test_config_semantic_sections(tmp_path):
    """Display multi-clock intent, payload bindings and Evidence without raw JSON."""
    values = {"name": "probe", "version": "1.0.0", "kind": "ip",
              "clock_domains": [{"name": "a", "clock": "clk_a", "period_ns": 20,
                                 "reset": "rst_a", "reset_polarity": "active_low"},
                                {"name": "b", "clock": "clk_b"}],
              "functional_ports": {"data_i": {"direction": "input", "width": 16, "signed": True}},
              "verification_interfaces": {"stream": {"direction": "input", "clock": "clk_a",
                  "valid": "valid_i", "fields": {"data": "data_i"}}},
              "clock_relationships": [{"clocks": ["clk_a", "clk_b"], "relation": "asynchronous"}]}
    result = ConfigResult("READ", False, tmp_path, tmp_path / ".fx/settings.json",
                          values, values, "CLEAN", "VERIFIED", "abc", "abc")
    renderer = ConfigRenderer()
    human = renderer.render(result, "show", False)
    for heading in ("Clock domains", "Reset domains", "Functional ports", "Verification interfaces",
                    "Payload bindings", "Clock relationships", "Evidence"):
        assert "\n\n" + heading in human
    assert "50" in human and "rst_a" in human and "data_i" in human and "asynchronous" in human
    assert "{" not in human and "[" not in human
    assert json.loads(renderer.render(result, "show", True))["values"] == values
    assert "Clock domains" not in renderer.render(result, "summary", False)


def test_shared_nested_cells():
    """Keep structured data readable in generic tables without dropping fields."""
    output = render_table("Release", ("Field", "Value"),
                          [("Qualification", {"level": "L2", "gates": ["rtl", "cdc"]})], color=False)
    assert "level: L2" in output and "gates:" in output and "rtl" in output and "cdc" in output
    assert "{" not in output and "[" not in output


def test_catalogue_human_show_has_sections(capsys, monkeypatch):
    """Keep the public named-PDK inspection human-readable and JSON opt-in."""
    from flexsoc.interfaces.cli.main import FlexSoCCLI

    monkeypatch.delenv("ORFS_ROOT", raising=False)
    monkeypatch.delenv("PDK_ROOT", raising=False)
    cli = FlexSoCCLI()
    assert cli(["pdk", "--show", "--name", "sky130"]) == 0
    human = capsys.readouterr().out
    assert "Catalogue Liberty corners" in human and "Physical views" in human
    assert "{" not in human and "[" not in human
    assert cli(["pdk", "--show", "--name", "sky130", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["details"]["sky130"]["library"] == "sky130_fd_sc_hd"
