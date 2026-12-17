"""Verify native scenario publication without pretending to execute RTL."""
from flexsoc.tasks.dv.rtl.functional.support_files import prepare_support
import ast
import json
from pathlib import Path

import pytest

from flexsoc.api.design.rtl.fsm.api import FSMAPI
from flexsoc.tasks.design.rtl.fsm import FSMRequest
from flexsoc.tasks.dv.rtl.functional.scenario import load_scenario


def execute(run, action, *, dv=False, rtl=False):
    """Use the existing public API and Executor for each FSM action."""
    return FSMAPI().execute(FSMRequest(action, "controller", run, rtl, dv))


def snapshot(run):
    """Capture file contents and times, excluding no authored data."""
    return {p.relative_to(run): (p.read_bytes(), p.stat().st_mtime_ns)
            for p in run.rglob("*") if p.is_file()}


def test_publish_direct_scenario(tmp_path):
    """Publish data and a discoverable native factory with explicit ownership."""
    execute(tmp_path, "setup")
    execute(tmp_path, "validate")
    standalone = execute(tmp_path, "run")
    assert len(standalone.outputs) == 4
    root = tmp_path / "dv/rtl/functional/scenarios"
    assert not root.exists()
    result = execute(tmp_path, "run", dv=True, rtl=True)
    assert len(result.outputs) == 9
    assert result.generation.freshness == "CLEAN"
    assert (root / "controller_patterns.json").read_bytes() == (
        tmp_path / "design/rtl/fsm/controller/controller_patterns.json").read_bytes()
    prepare_support(root.parent)
    scenario = load_scenario(root, "fsm_controller_transitions", seed=7)
    assert scenario.name == "fsm_controller_transitions" and scenario.seed == 7
    scenario.validate(clocks={"clk_i"}, interfaces={})
    tree = ast.parse((root / "fsm_controller_transitions.py").read_text())
    constants = {node.targets[0].id: ast.literal_eval(node.value) for node in tree.body
                 if isinstance(node, ast.Assign)}
    assert constants["RESET_EXPECTED"] == {"state_o": 0, "busy_o": 0}
    assert constants["HOLD_INPUTS"] == {
        "IDLE": {"done_i": 0, "start_i": 0}, "BUSY": {"done_i": 0, "start_i": 0}}
    before = snapshot(tmp_path)
    with pytest.raises(ValueError, match="repeat --publish-dv"):
        execute(tmp_path, "run", rtl=True)
    assert snapshot(tmp_path) == before
    with pytest.raises(ValueError, match="requires --run"):
        execute(tmp_path, "validate", dv=True)
    assert snapshot(tmp_path) == before


def test_preserve_existing_package_and_conflicting_scenario(tmp_path):
    """Never take ownership of an existing package or overwrite an authored case."""
    execute(tmp_path, "setup")
    execute(tmp_path, "validate")
    root = tmp_path / "dv/rtl/functional/scenarios"
    root.mkdir(parents=True)
    package = root / "__init__.py"
    package.write_text('"""Author-owned package."""\n')
    scenario = root / "fsm_controller_transitions.py"
    scenario.write_text('"""Author-owned scenario."""\n')
    before = snapshot(tmp_path)
    with pytest.raises(FileExistsError, match="unowned or edited"):
        execute(tmp_path, "run", dv=True)
    assert snapshot(tmp_path) == before
    scenario.unlink()
    generated = execute(tmp_path, "run", dv=True)
    assert len(generated.outputs) == 6
    assert str(package) not in generated.outputs
    assert package.read_text() == '"""Author-owned package."""\n'
    data = root / "controller_patterns.json"
    data.write_text(json.dumps([]))
    before = snapshot(tmp_path)
    with pytest.raises(FileExistsError, match="unowned or edited"):
        execute(tmp_path, "run", dv=True)
    assert snapshot(tmp_path) == before


def test_direct_dv_requires_a_reset_hold_vector(tmp_path):
    """Keep standalone generation available when the reset state cannot hold."""
    execute(tmp_path, "setup")
    folder = tmp_path / "design/rtl/fsm/controller"
    (folder / "controller.txt").write_text('IDLE -> BUSY : "1";\nBUSY -> IDLE : "done_i";\n')
    execute(tmp_path, "validate")
    before = snapshot(tmp_path)
    with pytest.raises(ValueError, match="holds the reset state"):
        execute(tmp_path, "run", dv=True)
    assert snapshot(tmp_path) == before
    assert execute(tmp_path, "run").status == "GENERATED"


def test_regenerate_missing_dv_outputs(tmp_path):
    """Recreate missing owned data and preserve all current artifact fingerprints."""
    execute(tmp_path, "setup")
    execute(tmp_path, "validate")
    result = execute(tmp_path, "run", dv=True)
    expected = result.generation.outputs.copy()
    data = tmp_path / "dv/rtl/functional/scenarios/controller_patterns.json"
    data.unlink()
    assert execute(tmp_path, "summary").generation.freshness == "STALE"
    assert execute(tmp_path, "run", dv=True).generation.outputs == expected
    assert Path(data).is_file()
