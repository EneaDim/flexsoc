"""Verify generic setup on hardware metadata independent of tutorial IPs."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import json

import pytest

from flexsoc.interfaces.cli.main import FlexSoCCLI


def test_generic_authoring_preserves_edits_and_rejects_unfinished_tests(tmp_path, monkeypatch, capsys):
    """Use actual setup and validation with an unrelated IP name and bank layout."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--ws", str(run), "--name", "packetizer"]) == 0
    settings = run / ".flexsoc/settings.json"
    values = json.loads(settings.read_text())
    values.update(clock_domains=[{"name": "transport", "clock": "link_clk_i", "reset": "clear_i",
                                 "reset_polarity": "active_high"},
                                {"name": "system", "clock": "sys_clk_i", "reset": "clear_i",
                                 "reset_polarity": "active_high"}],
                  csr_banks={name: {"domain": "system", "block": f"packetizer_{name}",
                                    "reg2hw": f"{name}_cfg", "hw2reg": f"{name}_status", "prefix": prefix}
                             for name, prefix in (("limits", "control"), ("status", "stats"))},
                  functional_ports={"payload_i": {"direction": "input", "width": 13, "signed": True},
                                    "result_o": {"direction": "output", "width": 24}})
    settings.write_text(json.dumps(values))
    assert cli(["config", "--validate"]) == 0
    for stage in ("spec", "model", "mtest", "csr", "rtl", "rtest"):
        assert cli([stage, "--setup"]) == 0, stage
    core = run / "design/rtl/core/packetizer_core.sv"
    text = core.read_text()
    assert text.count("input logic clear_i") == 1
    assert "input logic signed [12:0] payload_i" in text
    assert "output logic [23:0] result_o" in text
    assert "input packetizer_limits_reg_pkg::packetizer_limits_reg2hw_t limits_cfg" in text
    assert {p.stem for p in (run / "design/rtl/csr").glob("*.hjson")} == {"packetizer_limits", "packetizer_status"}
    core.write_text(text + "\n// authored edit\n")
    assert cli(["rtl", "--setup"]) == 0
    assert core.read_text().endswith("// authored edit\n")
    # Generic skeletons are not verified functional behavior.
    assert cli(["rtest", "--validate"]) != 0
    # Trace records incomplete observations; only Qualification awards acceptance.
    capsys.readouterr()
    assert cli(["trace", "--run", "--level", "L1", "--json"]) == 0
    trace = json.loads(capsys.readouterr().out)
    assert trace["status"] == "RECORDED" and trace["evidence_state"] == "CLEAN"
    assert trace["testplan_items"] == trace["model_covered"] == 0
    assert {"no requirements declared", "no testplan items declared",
            "Model Tests execution: NOT_RUN"} <= set(trace["issues"])
    assert cli(["qualify", "--run", "--level", "L1", "--itf", "all", "--json"]) == 1
    qualification = json.loads(capsys.readouterr().out)
    assert qualification["status"] == "FAILED" and qualification["issues"]
    assert qualification["checks"]["L1 coverage"] == "FAIL"
    assert not (run / ".flexsoc/qualification/L1/qualification.sha256").exists()


@pytest.mark.parametrize("bad", ({"direction": "inout", "width": 1},
                                 {"direction": "input", "width": 0},
                                 {"direction": "input", "width": True}))
def test_invalid_generic_port_hints(tmp_path, bad):
    """Reject non-representable authoring metadata before rendering SV."""
    from flexsoc.tasks.config.configuration import Configuration
    task = Configuration(tmp_path / "run")
    with pytest.raises(ValueError, match="invalid functional port"):
        task.check({"name": "widget", "functional_ports": {"signal_i": bad}})


def test_framework_templates_have_no_fixture_directories():
    """Keep authored examples outside the installable active template tree."""
    root = TEST_REPOSITORY / "src/flexsoc/templates"
    for scope in ("spec", "design/model", "design/rtl/csr", "design/rtl/ip", "dv/model", "dv/rtl/functional"):
        assert not any(path.is_file() and set(path.relative_to(root).parts) & {"single", "multi", "ethernet"} for path in (root / scope).rglob("*"))
    assert {p.name for p in (root / "dv/rtl/functional/tb/cocotb").glob("*.j2")} == {
        "tb.sv.j2", "tb.py.j2", "Makefile.j2"}
