"""Validate the vectorless native reporting contract and explicit assumptions."""
from pathlib import Path

import pytest

from flexsoc.tasks.signoff.opensta import context
from flexsoc.tasks.signoff.power import power_values
from flexsoc.templates.engine import templates


def test_vectorless_report_and_script(tmp_path):
    """Render the complete script without activity annotation and retain all power terms."""
    values = context(tmp_path, "demo", "post_syn", Path("/tech/cells.lib"), Path("/run/top.v"),
                     Path("/run/top.sdc"), None, "typical", "setup")
    script = templates.render("signoff/power_estimate/run.tcl.j2", **{**values,
        "analysis": "power_estimate", "activity_cmd": "-input", "activity_model": "primary_input_assumption",
        "activity": 0.2, "duty": 0.4})
    assert "set_power_activity -input -activity 0.2 -duty 0.4" in script
    assert "read_vcd" not in script and "FLEXSOC_SIGNOFF_COMPLETE" in script
    result = power_values("Total 1e-4 2e-4 3e-4 6e-4\n")
    assert result["dynamic_w"] == pytest.approx(3e-4)
    assert result["total_w"] == pytest.approx(6e-4)
    assert "annotated_percent" not in result


def test_optional_instance_estimation_and_legacy_settings(tmp_path):
    """Keep old vectorless settings valid and emit leaf reports only when requested."""
    from flexsoc.tasks.signoff.power_estimate.power_estimate import PowerEstimateRequest, PowerEstimateTask
    from tests.support.cli import CLIClient

    run = tmp_path / "run"
    CLIClient().execute("config", "--init", "--name", "demo", "--ws", run, "--isolated").require()
    task = PowerEstimateTask(PowerEstimateRequest("setup", run))
    task.setup()
    assert task.configuration()["instance_power"] is False
    task.settings.write_text('{"activity": 0.1, "duty": 0.5}')
    assert task.configuration()["instance_power"] is False
    task.settings.write_text('{"activity": 0.1, "duty": 0.5, "instance_power": true}')
    assert task.configuration()["instance_power"] is True
    values = context(tmp_path, "demo", "post_syn", Path("/tech/cells.lib"), Path("/run/top.v"),
                     Path("/run/top.sdc"), None, "typical", "setup")
    values.update(analysis="power_estimate", activity_cmd="-input", activity_model="primary_input_assumption",
                  activity=0.1, duty=0.5)
    plain = templates.render("signoff/power_estimate/run.tcl.j2", **values)
    detailed = templates.render("signoff/power_estimate/run.tcl.j2", **values, instance_power=True)
    assert "network_leaf_instances" not in plain and "network_leaf_instances" in detailed
    assert "report_power -instances" in detailed and "FLEXSOC_SIGNOFF_COMPLETE" in detailed
    task.settings.write_text('{"activity": 0.1, "duty": 0.5, "instance_power": 1}')
    with pytest.raises(ValueError, match="invalid power estimate settings"):
        task.configuration()
