"""Exercise tutorial L1 and RTL workflows using real public CLI processes."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import importlib.util
import json
import os
import shutil
import subprocess
import sys

import pytest
from scripts.run_ip_flow import fixture_settings


SCRIPT = TEST_REPOSITORY / "scripts/run_ip_flow.py"
REPOSITORY = SCRIPT.parents[1]


@pytest.mark.parametrize("profile,flow",
                         [(profile, flow) for profile in ("single", "multi", "ethernet")
                          for flow in ("l1", "rtl", "both")] +
                         [(profile, "l1") for profile in ("gpio", "rv_timer", "uart")])
def test_tutorial_workflow(tmp_path, profile, flow):
    """Build one isolated real tutorial run and inspect the promised outputs."""
    if shutil.which("fx") is None:
        pytest.skip("FlexSoC fx CLI executable is unavailable")
    if flow in ("rtl", "both"):
        if shutil.which("slang") is None:
            pytest.skip("Slang executable is unavailable")
        missing = [name for name in ("hjson", "mako", "mistletoe")
                   if importlib.util.find_spec(name) is None]
        if missing:
            pytest.skip("RegGen dependencies unavailable: " + ", ".join(missing))
        if not (REPOSITORY / "vendor/opentitan_reggen/util/regtool.py").is_file():
            pytest.skip("Vendored RegGen is unavailable")

    run = tmp_path / "runs" / f"{flow}_{profile}"
    library = tmp_path / "library"
    command = [sys.executable, str(SCRIPT), "--flow", flow,
               "--profile", profile, "--run", str(run),
               "--library", str(library)]
    # This generic lifecycle test needs only Python; the DSP E2E separately
    # exercises automatic all-language discovery and actual Octave execution.
    if profile != "ethernet":
        command.extend(("--languages", "python"))
    elif flow == "l1":
        # A common filter across heterogeneous fixtures must ignore absent pairs.
        command.extend(("--languages", "python", "c", "octave"))
    if flow in ("rtl", "both"):
        command.extend(("--period-ns", "10"))
    environment = os.environ.copy()
    environment["XDG_CONFIG_HOME"] = str(tmp_path / "xdg")
    result = subprocess.run(command, cwd=REPOSITORY, env=environment,
                            capture_output=True, text=True, timeout=240,
                            check=False)
    assert result.returncode == 0, (result.stdout, result.stderr)

    measurements = json.loads((run / ".flexsoc/workflow_summary.json").read_text())
    assert measurements["status"] == "COMPLETED" and measurements["elapsed_seconds"] > 0
    assert "FlexSoC workflow summary" in result.stdout
    assert "Artifacts written" in result.stdout and "Workspace size" in result.stdout
    assert "Measurements: .flexsoc/workflow_summary.json" in result.stdout
    assert measurements["workspace_bytes"] > 0 and measurements["steps"]
    assert all(step["exit_code"] == 0 and step["elapsed_seconds"] > 0 for step in measurements["steps"])
    assert all("--isolated" in step["command"] for step in measurements["steps"])
    name = fixture_settings(profile)["name"]
    if flow in ("l1", "both"):
        for stage in ("spec", "model", "mtest"):
            assert f"+ fx {stage} --setup" in result.stdout
        assert not (run / "dv/model/scenarios/functional.py").exists()
        assert (run / ".flexsoc/qualification/L1/qualification.json").is_file()
        assert (library / name / fixture_settings(profile)["version"] / ".flexsoc/manifest.json").is_file()
        restored = run.with_name(f"{run.name}_l1_reloaded")
        assert (restored / "spec/cds.md").is_file()
        if profile == "ethernet":
            assert "Model languages: python\n" in result.stdout
            # A functional fixture, not a manufactured Ethernet RTL MAC.
            test_results = json.loads((run / "dv/model/results/summary.json").read_text())
            assert len(test_results["cases"]) == 60
    if flow in ("rtl", "both"):
        for interface in ("reg_iface", "tlul", "axi_lite"):
            folder = run / "design/rtl/interfaces" / interface
            assert (folder / f"{name}.sv").is_file()
            assert (folder / "graph/graph.json").is_file()
            report = json.loads((folder / "sdc/results/summary.json").read_text())
            assert report["status"] in {"GENERATED", "PARTIAL"}
            assert (folder / "sdc" / f"{name}.sdc").is_file()
    if flow == "rtl":
        assert not (run / ".flexsoc/qualification/L1/qualification.json").exists()
