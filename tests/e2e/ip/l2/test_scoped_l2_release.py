"""Exercise tutorial L1 and RTL workflows using real public CLI processes."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


SCRIPT = TEST_REPOSITORY / "scripts/run_ip_flow.py"
REPOSITORY = SCRIPT.parents[1]


@pytest.mark.e2e
def test_scoped_l2_csr_release(tmp_path):
    """Exercise L2 release with real tools and explicitly test-only crossing reviews."""
    tools = ("fx", "gcc", "octave", "slang", "verilator", "verilator_coverage",
             "cocotb-config", "yosys", "sby", "bitwuzla", "yosys-smtbmc", "timeout")
    modules = ("cocotb", "cocotbext", "hjson", "mako", "mistletoe")
    missing = [name for name in tools if not shutil.which(name)]
    missing += [name for name in modules if importlib.util.find_spec(name) is None]
    if missing:
        pytest.skip("real L2 prerequisites missing: " + ", ".join(missing))
    run, library = tmp_path / "run", tmp_path / "library"
    environment = dict(os.environ, XDG_CONFIG_HOME=str(tmp_path / "xdg"))
    result = subprocess.run([sys.executable, str(SCRIPT), "--profile", "single", "--itf", "reg_iface",
                             "--formal", "--run", str(run), "--library", str(tmp_path / "l1_library")],
                            cwd=REPOSITORY, env=environment, capture_output=True, text=True, timeout=1800)
    (tmp_path / "workflow.log").write_text(result.stdout + "\n" + result.stderr)
    assert result.returncode == 0, (result.stdout, result.stderr)
    run = run.with_name(f"{run.name}_l1_reloaded")

    def execute(*args):
        """Execute a public release action, keeping native diagnostics on failure."""
        result = subprocess.run(["fx", *map(str, args), "--isolated", "--json"], cwd=REPOSITORY,
                                env=environment, capture_output=True, text=True, timeout=300)
        assert result.returncode == 0, (args, result.stdout, result.stderr)
        return json.loads(result.stdout)

    formal = execute("formal", "--summary", "--scope", "csr", "--itf", "reg_iface",
                     "--require-eligible", "--ws", run)
    assert formal["acceptance"] == "ELIGIBLE"
    ip = execute("formal", "--summary", "--scope", "ip", "--itf", "reg_iface", "--ws", run)
    assert ip["acceptance"] == "NOT_ELIGIBLE" and not ip["records"]
    # Exercise explicit native gate allocations in this disposable workspace only.
    # The fixture and its original functional test allocations remain unchanged.
    import yaml
    plan_path = run / "spec/testplan.yaml"
    plan = yaml.safe_load(plan_path.read_text())
    functional_row = next(row for row in plan["items"] if row["qualification_level"] == "L2")
    functional_row["qualification_gates"] = ["cdc", "rdc"]
    plan["items"].append({"id": "TEST-NATIVE-GATES", "requirements": functional_row["requirements"],
                          "qualification_level": "L2", "qualification_gates": ["cdc", "rdc", "formal", "coverage"]})
    plan_path.write_text(yaml.safe_dump(plan, sort_keys=False))
    execute("spec", "--validate", "--ws", run)
    execute("trace", "--run", "--level", "L1", "--ws", run)
    execute("qualify", "--run", "--level", "L1", "--itf", "reg_iface", "--ws", run)
    execute("trace", "--run", "--level", "L2", "--itf", "reg_iface", "--ws", run)
    trace = execute("trace", "--show", "--level", "L2", "--itf", "reg_iface", "--ws", run)
    assert set(trace["qualification_allocations"]) == {functional_row["id"], "TEST-NATIVE-GATES"}
    assert all(row["status"] == "DEFERRED_TO_QUALIFICATION"
               for row in trace["qualification_allocations"].values())
    assert trace["evidence_state"] == "CLEAN" and not trace["issues"], trace
    assert trace["rtl_covered"] == trace["rtl_required"] and trace["rtl_required"] > 0
    # Exercise the actual review lifecycle in this disposable pytest run only.
    # A test acceptance is not an engineering sign-off or a technical PASS.
    reviewed = []
    for scope in ("cdc", "rdc"):
        common = ("--itf", "reg_iface", "--ws", run)
        before = execute(scope, "--summary", *common)
        assert (before["freshness"], before["integrity"], before["upstream"]) == (
            "CLEAN", "VERIFIED", "CLEAN"), before
        assert before["technical_status"] in {"PASS", "REVIEW"}, before
        assert before["review"]["status"] in {"PASS", "PASS_REVIEWED", "OPEN"}, before
        technical = {Path(before[key]): Path(before[key]).read_bytes()
                     for key in ("summary", "report")}
        if before["review"]["status"] == "OPEN":
            execute(scope, "--accept", "all",
                    "-m", "Test-only acceptance for release lifecycle; not engineering sign-off",
                    "--reviewer", "pytest", "--reference", "test_scoped_l2_csr_release", *common)
        closed = execute(scope, "--summary", "--require-closed", *common)
        assert closed["review"]["status"] in {"PASS", "PASS_REVIEWED"}, closed
        assert closed["technical_status"] == before["technical_status"]
        assert closed["review"]["snapshot"] == before["review"]["snapshot"]
        assert all(path.read_bytes() == value for path, value in technical.items())
        if closed["review"]["status"] == "PASS_REVIEWED":
            assert closed["review"]["ledger_state"] == "VERIFIED"
            reviewed.append(scope)
    execute("csr", "--sw", "--force", "--ws", run)
    decision = execute("qualify", "--run", "--level", "L2", "--itf", "reg_iface", "--ws", run)
    assert decision["status"] == "QUALIFIED"
    for scope in reviewed:
        assert decision["checks"][f"reg_iface / {scope.upper()}"] == "PASS_REVIEWED"
    for item in (functional_row["id"], "TEST-NATIVE-GATES"):
        assert decision["checks"][f"reg_iface / Testplan {item}"] == ("PASS_REVIEWED" if reviewed else "PASS")
    # Exercise the consolidated runner on the reviewed native result.
    publication = subprocess.run([sys.executable, str(SCRIPT), "--profile", "single",
                                  "--flow", "publish", "--itf", "reg_iface", "--run", str(run),
                                  "--library", str(library)], cwd=REPOSITORY, env=environment,
                                 capture_output=True, text=True, timeout=600)
    assert publication.returncode == 0, (publication.stdout, publication.stderr)
    published_run = run.with_name(f"{run.name}_l2_reloaded")
    published = execute("qualify", "--show", "--level", "L2", "--itf", "reg_iface", "--ws", published_run)
    assert published["status"] == "QUALIFIED" and published["interfaces"] == ["reg_iface"]
    attestation_path = published_run / ".fx/qualification/L2/reg_iface/qualification.json"
    assert Path(published["report"]) == attestation_path and attestation_path.is_file()
    assert attestation_path.with_suffix(".sha256").is_file()
    release = library / "demo/1.0.0"
    manifest = json.loads((release / ".fx/manifest.json").read_text())
    assert manifest["interfaces"] == ["reg_iface"]
    # New releases seal the compressed native AST; historical releases remain unchanged.
    ast_path = "design/rtl/interfaces/reg_iface/graph/ast.json.gz"
    assert ast_path in manifest["files"]
    assert ast_path.removesuffix(".gz") not in manifest["files"]
    from flexsoc.tasks.design.soc.composition import Instance
    from flexsoc.tasks.design.soc.imports import ReleaseResolver
    resolver = ReleaseResolver(library, REPOSITORY, tmp_path / "selected_graph")
    selected = resolver.release(Instance("demo0", "demo", "1.0.0", "reg_iface", "main", {}, (), {}))
    assert selected["ports"] and selected["csr_size"] > 0
    assert f"packages/demo/1.0.0/{ast_path}" in resolver.files
    attestation = json.loads((release / manifest["attestation"]).read_text())
    assert attestation["policy"] == "flexsoc-l2-v4"
    assert ".fx/trace/L2/reg_iface/summary.json" in manifest["files"]
    assert ".fx/evidence/trace_l2/reg_iface/evidence.json" in manifest["files"]
    for scope in reviewed:
        stage = f"dv/rtl/{scope}/reg_iface"
        assert f"{stage}/reviews.json" in manifest["files"]
        assert f".fx/evidence/{stage}/reviews/evidence.json" in manifest["files"]
    proof_paths = [name for name in manifest["files"] if name.startswith("dv/rtl/formal/results/")]
    assert proof_paths and all(name.startswith("dv/rtl/formal/results/reg_iface/csr_") for name in proof_paths)
    restored = tmp_path / "restored"
    shutil.rmtree(run)
    loaded = execute("package", "--load", release, "--ws", restored)
    assert loaded["qualification"] == "QUALIFIED"
    restored_graph = execute("graph", "--show", "--itf", "reg_iface", "--ws", restored)
    assert restored_graph["status"] == "CLEAN" and restored_graph["integrity"] == "VERIFIED"
    assert Path(restored_graph["ast"]).name == "ast.json.gz"
    assert execute("qualify", "--show", "--level", "L2", "--itf", "reg_iface", "--ws", restored)["status"] == "QUALIFIED"
    # The original run must not be a fallback for any native result or source.
    hardware = {name: digest for name, digest in manifest["files"].items()
                if name.startswith(("design/rtl/core/", "design/rtl/interfaces/", "dv/rtl/",
                                    ".fx/evidence/dv/rtl/"))}
    for source in (restored / "design/rtl/csr/sw").glob("*.c"):
        source.unlink()
    stale = execute("evidence", "--show", "--ws", restored)
    assert {entry["stage"] for entry in stale["stages"] if entry["freshness"] == "STALE"} == {"design/rtl/csr/sw"}
    execute("csr", "--sw", "--force", "--ws", restored)
    evidence = execute("evidence", "--show", "--ws", restored)
    sw = next(entry for entry in evidence["stages"] if entry["stage"] == "design/rtl/csr/sw")
    assert (sw["freshness"], sw["integrity"]) == ("CLEAN", "VERIFIED")
    assert len(sw["outputs"]) == 3
    assert execute("qualify", "--run", "--level", "L2", "--itf", "reg_iface", "--ws", restored)["status"] == "QUALIFIED"
    # No hardware producer was rerun or native artifact silently modified.
    import hashlib
    for name, digest in hardware.items():
        assert hashlib.sha256((restored / name).read_bytes()).hexdigest() == digest, name
    republished = tmp_path / "republished"
    execute("package", "--save", "--level", "L2", "--itf", "reg_iface", "--ws", restored, "--library", republished)
    reloaded = tmp_path / "reloaded"
    assert execute("package", "--load", republished / "demo/1.0.0", "--ws", reloaded)["qualification"] == "QUALIFIED"
