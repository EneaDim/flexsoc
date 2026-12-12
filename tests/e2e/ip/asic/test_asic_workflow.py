"""Run the entire native ASIC flow on the existing IP fixtures, without physical signoff."""
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from flexsoc.tasks.core.pdk.views import Technology
from tests.support.cli import CLIClient
from tests.support.paths import REPOSITORY


@pytest.mark.eda
@pytest.mark.e2e
@pytest.mark.parametrize("profile,interface,test,pdk", (
    ("single", "tlul", "smoke", "sky130"),
    ("single", "tlul", "smoke", "ihp-sg13g2"),
    ("multi", "tlul", "smoke", "sky130"),
    ("multi", "tlul", "smoke", "ihp-sg13g2"),
    ("single", "tlul", "smoke", "nangate45"),
    ("fsm", "reg_iface", "fsm_controller_transitions", "nangate45"),
    ("multi", "tlul", "smoke", "nangate45"),
    ("uart", "tlul", "smoke", "nangate45"),
    ("ethernet", "tlul", "gmii_full_duplex", "nangate45"),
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
        if stage == "signoff":
            scope += ("--test", test)
        result = client.execute(stage, "--show", *scope, "--itf", interface, "--ws", run,
                                "--isolated", "--json").require().json()
        assert result["freshness"] == "CLEAN" and result["integrity"] == "VERIFIED", result
        records[result["stage"]] = result
        if stage != "signoff":
            assert result["status"] == "GENERATED"
            assert all((run / name).stat().st_size > 0 for name in result["details"]["artifacts"].values())
            top = json.loads((run / ".fx/settings.json").read_text())["name"]
            assert (run / result["details"]["artifacts"]["netlist"]).name == f"{top}.v"
            if stage == "syn":
                assert Path(result["details"]["artifacts"]["gold"]).name == f"{top}_gold.json"
            assert result["details"]["attempt"].endswith("/0001")
            assert (run / result["details"]["artifacts"]["qor"]).is_file()
            if stage == "syn":
                assert result["details"]["qor_metrics"]["cell_count"] > 0
                assert result["details"]["qor_metrics"]["cell_area"] > 0
                assert result["details"]["qor_metrics"]["strategy"] == "logical"
                assert not (run / result["details"]["attempt"] / "logs/floorplan.log").exists()
        else:
            assert result["status"] == "COMPLETE", result
            details = result["details"]
            assert details["eqy"]["status"] == "PASS" and details["eqy"]["partitions"] > 0
            assert details["gls"]["status"] == "PASS" and details["gls"]["checks"] > 0
            assert details["sta"]["modes"]["setup"]["status"] == "PASS"
            assert details["sta"]["modes"]["hold"]["status"] in ({"PASS", "ADVISORY", "REVIEW"} if scope[1] == "post_syn" else {"PASS"})
            for corner in details["sta"]["corners"].values():
                hold = corner["modes"]["hold"]
                if scope[1] == "post_syn" and hold["violating_endpoints"] > 0:
                    assert hold["status"] == "ADVISORY"
                assert corner["constraint_ok"] == 1
                assert corner["modes"]["setup"]["reported_paths"] > 0
                assert Path(corner["script"]).is_file()
            assert Path(details["sta"]["qor"]).is_file()
            assert details["power_estimate"]["total_w"] >= 0
            assert 0 < details["power_analysis"]["annotated_percent"] <= 100
            assert details["fusion"]["matched_stage_instances"] > 0
            assert details["eqy"]["proven_partitions"] == details["eqy"]["partitions"]
            assert details["eqy"]["unproven_partitions"] == 0
            assert details["gls"]["trace_window"]["duration_s"] > 0
            assert details["power_analysis"]["annotated_pins"] > 0
            assert details["power_analysis"]["trace_window_energy_j_estimate"] >= 0
            assert details["fusion"]["unique_matched_instances"] > 0
            assert Path(details["fusion"]["instance_report"]).is_file()
            assert not (run / details["fusion"]["attempt"] / "analysis.tcl").exists()
            if scope[1] == "post_impl":
                assert details["comparison"]["status"] == "AVAILABLE"
    # An unchanged workflow must not replace any native attempt or sealed stage result.
    before = {p.relative_to(run): p.read_bytes() for p in (run / ".fx/evidence").rglob("evidence.json")}
    subprocess.run(argv, cwd=REPOSITORY, check=True, timeout=21600)
    after = {p.relative_to(run): p.read_bytes() for p in (run / ".fx/evidence").rglob("evidence.json")}
    assert before == after
    summary = json.loads((run / ".fx/workflow_summary.json").read_text())
    assert summary["status"] == "COMPLETED"


@pytest.mark.eda
@pytest.mark.e2e
def test_native_scoped_asic_release(tmp_path):
    """Qualify and package a real portable workload without claiming EQY."""
    from flexsoc.reporting.verification import vector_review
    from flexsoc.tasks.core.package.release import Release
    from flexsoc.tasks.core.evidence.store import EvidenceStore

    required = ("fx", "slang", "yosys", "sta", "openroad", "klayout",
                "verilator", "cocotb-config", "make")
    missing = [name for name in required if shutil.which(name) is None]
    missing += [name for name in ("cocotb", "hjson", "mako", "mistletoe")
                if importlib.util.find_spec(name) is None]
    if not (REPOSITORY / "vendor/opentitan_reggen/util/regtool.py").is_file():
        missing.append("vendored RegGen")
    if missing:
        pytest.skip("native scoped release prerequisites unavailable: " + ", ".join(missing))

    # Keep the optional-proof exercise independent of the existing EQY matrix.
    # Use Nangate45 for a bounded native CI case, not a substitute for SKY130.
    run = tmp_path / "single"
    workload = "impulse_response"
    subprocess.run([sys.executable, str(REPOSITORY / "scripts/run_ip_flow.py"),
                    "--flow", "asic", "--profile", "single", "--itf", "tlul",
                    "--pdk", "nangate45", "--test", workload, "--skip-eqy",
                    "--jobs", "2", "--run", str(run)],
                   cwd=REPOSITORY, check=True, timeout=21600)
    client = CLIClient(external=True)
    for level, abstraction in (("L3", "post_syn"), ("L4", "post_impl")):
        scope = ("--itf", "tlul", "--test", workload)
        aggregate = client.execute("signoff", "--show", "--stage", abstraction,
                                   *scope, "--ws", run, "--isolated", "--json").require().json()
        assert aggregate["status"] == "COMPLETE", aggregate
        assert aggregate["details"]["eqy"]["status"] == "NOT_RUN"
        decision = client.execute("qualify", "--run", "--level", level, *scope,
                                  "--ws", run, "--isolated", "--json").require().json()
        assert decision["status"] == "QUALIFIED", decision
        assert decision["checks"]["EQY"].startswith("NOT_RUN")
        saved = client.execute("package", "--save", "--level", level, *scope,
                               "--library", tmp_path / f"{level}_library",
                               "--ws", run, "--isolated", "--json").require().json()
        release = Release(Path(saved["path"]))
        assert release.manifest["workload"] == workload
        assert release.manifest["level"] == level
        restored = tmp_path / f"{level}_restored"
        loaded = client.execute("package", "--load", saved["path"], "--ws", restored,
                                "--isolated", "--json").require().json()
        assert loaded["status"] == "LOADED"
        # A relocated package may be historical. Its entire sealed inventory
        # must nevertheless be byte-identical to the qualified source.
        for path, digest in release.manifest["files"].items():
            assert EvidenceStore.sha256(restored / path) == digest
        if level == "L4":
            assert any(path.endswith("6_final.gds") for path in release.manifest["files"])
    row = next(row for row in vector_review(run, REPOSITORY, "tlul")["sections"][0]["rows"]
               if row["case"] == workload and row["seed"] == 1)
    assert row["model"] == "PASS (verified export)"
    assert all(row[column] == "PASS (verified replay)" for column in ("rtl", "gls_syn", "gls_impl")), row
    summary = json.loads((run / ".fx/workflow_summary.json").read_text())
    assert summary["status"] == "PARTIAL"
    assert set(summary["deferred_analyses"]) == {"signoff/post_syn/tlul/eqy", "signoff/post_impl/tlul/eqy"}
