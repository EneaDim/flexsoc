"""Verify generated scenario discovery, independent pattern checks and DV Evidence."""
import json
from pathlib import Path
import runpy
import shutil

from flexsoc.tasks.dv.rtl.functional.scenario import load_scenario
from tests.support.cli import CLIClient
from tests.support.paths import REPOSITORY


FIXTURE = REPOSITORY / "tests/fixtures/fsm"


def test_published_scenario_acceptance(tmp_path):
    """Accept real generated scenarios without invoking a simulator implicitly."""
    cli = CLIClient()

    def execute(*args, expected=0):
        """Execute a public operation and decode the actual Result."""
        return cli.execute(*args, "--ws", tmp_path, "--isolated", "--json").require(expected).json()

    execute("config", "--init", "--name", "fsm_ip")
    shutil.copyfile(FIXTURE / "config/settings.json", tmp_path / ".fx/settings.json")
    execute("config", "--validate")
    for section in ("design/rtl/fsm", "design/model", "dv/rtl/functional"):
        shutil.copytree(FIXTURE / section, tmp_path / section, dirs_exist_ok=True)
    args = ("fsm", "--name", "controller")
    execute(*args, "--validate")
    result = execute(*args, "--run", "--publish-rtl", "--publish-dv")
    assert result["generation"]["freshness"] == "CLEAN"
    assert result["details"] == {"steps": 28, "transitions": 16}
    scenarios = tmp_path / "dv/rtl/functional/scenarios"
    data = scenarios / "controller_patterns.json"
    model = runpy.run_path(str(FIXTURE / "design/model/fsm_ip_model.py"))
    state = "RESET"
    edges = set()
    for pattern in json.loads(data.read_text()):
        assert pattern["from"] == state
        assert set(pattern["inputs"]) == set(model["INPUTS"])
        state = model["step"](state, pattern["inputs"])
        assert state == pattern["to"]
        assert pattern["expected"] == model["outputs"](state)
        edges.add((pattern["from"], state))
    assert len(edges) == 16 and state == "RESET"
    execute("rtest", "--setup")
    for name in ("fsm_controller_transitions", "controller_contract", "smoke"):
        load_scenario(scenarios, name).validate(clocks={"clk_i"}, interfaces={})
    accepted = execute("rtest", "--validate")
    assert accepted["status"] == "VALIDATED"
    assert accepted["scenarios"] == {"controller_contract": "CLEAN",
                                    "fsm_controller_transitions": "CLEAN", "smoke": "CLEAN"}
    assert not (tmp_path / "dv/rtl/functional/interfaces").exists()
    # JSON is an actual accepted DV dependency, not an external unsealed file.
    data.write_text(data.read_text() + "\n")
    assert execute("rtest", "--summary")["scenarios"] == {
        "controller_contract": "STALE", "fsm_controller_transitions": "STALE", "smoke": "STALE"}
    assert execute(*args, "--summary")["generation"]["freshness"] == "STALE"
    rejected = cli.execute(*args, "--run", "--publish-rtl", "--publish-dv",
                           "--ws", tmp_path, "--isolated")
    assert rejected.exit_code != 0 and "unowned or edited" in rejected.stderr


def test_public_dv_flag(tmp_path):
    """Expose the publication flag in help and reject conflicting actions."""
    cli = CLIClient()
    assert "--publish-dv" in cli.execute("fsm", "-h").require().stdout
    result = cli.execute("fsm", "--name", "controller", "--setup", "--publish-dv",
                         "--ws", tmp_path, "--isolated")
    assert result.exit_code == 2
    assert not (Path(tmp_path) / "design").exists()
