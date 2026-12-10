"""Exercise the shared fixture runner with independent real workspaces."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import json
import shutil

import pytest

from scripts.run_ip_flow import IPFlowRunner


def test_workflow_explicit_workspace_is_independent(tmp_path, monkeypatch):
    """Direct fixture configuration must not inherit another workspace or require main()."""
    if shutil.which("fx") is None:
        pytest.skip("public fx executable unavailable")
    ambient = tmp_path / "ambient"
    monkeypatch.setenv("FLEXSOC_WS", str(ambient))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(TEST_REPOSITORY)
    first, second = tmp_path / "single", tmp_path / "multi"
    runner = IPFlowRunner()
    runner.configure(first, "single")
    other = IPFlowRunner()
    other.configure(second, "multi")
    assert len(runner.steps) == len(other.steps) == 2
    assert runner.steps is not other.steps
    for run in (first, second, first):
        output = runner.run_cli(run, "config", "--show", "--json", capture=True)
        data = json.loads(output.stdout)
        assert data["freshness"] == "CLEAN"
        expected = json.loads((run / ".flexsoc/settings.json").read_text())
        expected.setdefault("kind", "ip")  # Config read normalizes the default.
        assert data["values"] == expected
    assert not ambient.exists()
    assert first.is_dir() and second.is_dir()
    assert len(json.loads((first / ".flexsoc/settings.json").read_text())["clock_domains"]) != len(json.loads((second / ".flexsoc/settings.json").read_text())["clock_domains"])


def test_publish_requires_l1_and_load_scope_is_explicit(tmp_path, monkeypatch):
    """Use actual CLI Results to reject an unqualified run and an incompatible Load."""
    if shutil.which("fx") is None:
        pytest.skip("public fx executable unavailable")
    monkeypatch.chdir(TEST_REPOSITORY)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "run"
    runner = IPFlowRunner()
    runner.configure(run, "gpio", 10.0)
    library = tmp_path / "library"
    with pytest.raises(ValueError, match="qualification is not current"):
        runner.publish_l2(run, "gpio", library, "all")
    assert not library.exists()
    runner.run_l1(run, "gpio", interface="reg_iface")
    restored = runner.save_and_reload(run, library, "gpio", "1.0.0", interface="reg_iface")
    assert restored != run and restored.is_dir()
    wrong = tmp_path / "wrong_scope"
    with pytest.raises(ValueError, match="failed"):
        runner.load_qualified(library / "gpio/1.0.0", wrong, "L1", "all")
    assert not wrong.exists()
