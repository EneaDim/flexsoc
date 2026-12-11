"""Exercise authored ASIC settings and recovered synthesis algorithms without EDA claims."""
import json
from pathlib import Path

import pytest

from flexsoc.tasks.syn.algorithms import SYNTHESIS_PROFILES, SynthesisAlgorithms
from flexsoc.tasks.syn.common import ASICRequest, external_hashes, current_external, number
from flexsoc.tasks.core.pdk.views import Technology, absolute_path
from flexsoc.api.impl.api import ImplAPI
from flexsoc.executors.local import LocalExecutor
from tests.support.cli import CLIClient


@pytest.mark.parametrize("profile", SYNTHESIS_PROFILES)
def test_abc_profiles(profile):
    """Retain each authored optimization recipe and clock conversion."""
    script = SynthesisAlgorithms.abc_script(profile, 7.5)
    assert "strash" in script and "print_stats -m" in script
    if profile.startswith("delay"):
        assert "7500" in script


def test_reset_preservation(tmp_path):
    """Preserve real Yosys JSON async FF structure without editing RTL."""
    source, output = tmp_path / "pre.json", tmp_path / "preserved.json"
    design = {"modules": {"demo": {"cells": {"reset_ff": {"type": "$adff", "attributes": {}},
                                                   "data_ff": {"type": "$dff", "attributes": {}}}}}}
    source.write_text(json.dumps(design))
    assert SynthesisAlgorithms.apply_async_sequential_preservation(source, output, "demo") == ("reset_ff",)
    assert json.loads(source.read_text()) == design
    cells = json.loads(output.read_text())["modules"]["demo"]["cells"]
    assert cells["reset_ff"]["attributes"]["keep"] == "00000000000000000000000000000001"
    assert cells["data_ff"]["attributes"] == {}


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


def test_impl_lifecycle(tmp_path):
    """Exercise the API/Executor on authored settings, then observe stale acceptance."""
    run = tmp_path / "run"
    CLIClient().execute("config", "--init", "--name", "demo", "--ws", run, "--isolated").require()
    api = ImplAPI(LocalExecutor())
    request = ASICRequest("setup", run)
    result = api.execute(request)
    path = Path(result.settings)
    original = path.read_bytes()
    assert result.status == "CREATED"
    assert api.execute(request).status == "PRESERVED"
    assert path.read_bytes() == original
    assert api.execute(ASICRequest("validate", run)).authored == "CLEAN"
    settings = json.loads(original)
    settings["jobs"] = 3
    path.write_text(json.dumps(settings))
    assert api.execute(ASICRequest("show", run)).authored == "STALE"
    with pytest.raises(ValueError, match="ACCEPTED/CLEAN/VERIFIED"):
        api.execute(ASICRequest("run", run))
    assert api.execute(ASICRequest("setup", run)).status == "PRESERVED"
    assert json.loads(path.read_text())["jobs"] == 3
    assert api.execute(ASICRequest("validate", run)).status == "ACCEPTED"
    with pytest.raises(ValueError, match="missing, failed or stale"):
        api.execute(ASICRequest("run", run))
    assert not (run / "impl/reg_iface/attempts").exists()
