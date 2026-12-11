"""Run the entire native ASIC flow on the existing IP fixtures, without physical signoff."""
import importlib.util
import json
import shutil
import subprocess
import sys

import pytest

from flexsoc.tasks.core.pdk.views import Technology
from tests.support.cli import CLIClient
from tests.support.paths import REPOSITORY


@pytest.mark.eda
@pytest.mark.e2e
@pytest.mark.parametrize("profile,interface,test,pdk", (
    ("single", "tlul", "smoke", "nangate45"),
    ("fsm", "reg_iface", "fsm_controller_transitions", "nangate45"),
    ("multi", "tlul", "smoke", "nangate45"),
    ("uart", "tlul", "smoke", "nangate45"),
    ("ethernet", "tlul", "gmii_full_duplex", "nangate45"),
    ("single", "tlul", "smoke", "sky130"),
    ("single", "tlul", "smoke", "ihp-sg13g2"),
))
def test_native_asic_workflow(tmp_path, profile, interface, test, pdk):
    """Require actual mapped/routed netlists, proofs, workload checks and timing/power reports."""
    required = ("fx", "slang", "yosys", "eqy", "sby", "bitwuzla", "sta", "openroad", "klayout",
                "verilator", "cocotb-config", "make")
    missing = [name for name in required if shutil.which(name) is None]
    missing += [name for name in ("cocotb", "hjson", "mako", "mistletoe") if importlib.util.find_spec(name) is None]
    if missing:
        pytest.skip("native ASIC prerequisites unavailable: " + ", ".join(missing))
    tech = Technology.read(Technology.defaults(pdk))
    assert tech.liberty.is_file()
    run = tmp_path / profile
    argv = [sys.executable, str(REPOSITORY / "scripts/run_ip_flow.py"), "--flow", "asic", "--profile", profile,
            "--pdk", pdk, "--itf", interface, "--test", test, "--run", str(run)]
    subprocess.run(argv, cwd=REPOSITORY, check=True, timeout=21600)
    client = CLIClient(external=True)
    records = {}
    for stage, scope in (("syn", ()), ("signoff", ("--stage", "post_syn")), ("impl", ()),
                         ("signoff", ("--stage", "post_impl"))):
        result = client.execute(stage, "--show", *scope, "--itf", interface, "--ws", run,
                                "--isolated", "--json").require().json()
        assert result["freshness"] == "CLEAN" and result["integrity"] == "VERIFIED", result
        records[result["stage"]] = result
        if stage != "signoff":
            assert result["status"] == "GENERATED"
            assert all((run / name).stat().st_size > 0 for name in result["details"]["artifacts"].values())
        else:
            assert result["status"] == "COMPLETE", result
            details = result["details"]
            assert details["eqy"]["status"] == "PASS" and details["eqy"]["partitions"] > 0
            assert details["gls"]["status"] == "PASS" and details["gls"]["checks"] > 0
            assert details["sta"]["modes"]["setup"]["status"] == "PASS"
            assert details["sta"]["modes"]["hold"]["status"] in ({"PASS", "REVIEW"} if scope[-1] == "post_syn" else {"PASS"})
            assert details["power_estimate"]["total_w"] >= 0
            assert 0 < details["power_analysis"]["annotated_percent"] <= 100
            assert details["fusion"]["matched_stage_instances"] > 0
    # An unchanged workflow must not replace any native attempt or sealed stage result.
    before = {p.relative_to(run): p.read_bytes() for p in (run / ".flexsoc/evidence").rglob("evidence.json")}
    subprocess.run(argv, cwd=REPOSITORY, check=True, timeout=21600)
    after = {p.relative_to(run): p.read_bytes() for p in (run / ".flexsoc/evidence").rglob("evidence.json")}
    assert before == after
    summary = json.loads((run / ".flexsoc/workflow_summary.json").read_text())
    assert summary["status"] == "COMPLETED"
