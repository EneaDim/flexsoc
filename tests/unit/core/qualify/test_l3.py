"""Exercise L3 policy and real Evidence seals at controlled producer boundaries.

These component tests never claim native synthesis or signoff success.
"""
import json
from types import SimpleNamespace

import pytest

from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.core.qualify.qualify import QualifyRequest, QualifyTask, Qualification
from flexsoc.tasks.core.qualify import asic
from flexsoc.tasks.core.asic import ASICReader
from flexsoc.tasks.signoff.signoff import SignoffTask


BUS = "tlul"
BASE = f"signoff/post_syn/{BUS}"
SYN = f"syn/{BUS}"


def decide(run, action="run", workload="smoke"):
    """Use the production Task and its real attestation persistence."""
    return QualifyTask(QualifyRequest(action, run, "L3", BUS, workload)).run()


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    """Seal controlled observations with real artifact inventories and dependency edges."""
    run = tmp_path / "candidate"
    store = EvidenceStore(run)

    def write(name, value):
        path = run / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value) if isinstance(value, dict) else value)
        return name

    def inventory(names):
        return {name: run / name for name in names}

    def closure(stage):
        entry = store.inspect_one(stage)
        return set(entry.inputs) | set(entry.outputs) | {
            entry.record.relative_to(run).as_posix(),
            entry.record.with_suffix(".sha256").relative_to(run).as_posix(),
        }

    common = {write(".fx/settings.json", {"name": "demo", "version": "1.0.0"}),
              write("pdk/settings.json", {}), write("pdk/views.json", {})}
    store.publish("accept", "pdk", inventory(common - {".fx/settings.json"}))
    common |= closure("pdk")
    external_path = tmp_path / "liberty.lib"
    external_path.write_text("controlled technology")

    def publish(stage, data, dependencies=(), outputs=(), accepted=()):
        """Model the actual ASIC record shape with explicit consumed inventories."""
        setting = write(f"{stage}/settings.json", {})
        store.publish("accept", stage, inventory([setting]))
        inputs = common | closure(stage)
        for dependency in dependencies:
            inputs |= closure(f"{dependency}/execution")
        for dependency in accepted:
            inputs |= closure(dependency)
        name = write(f"{stage}/execution/summary.json", {
            **data, "external": {str(external_path): store.sha256(external_path)},
        })
        store.publish("record", f"{stage}/execution", inventory(inputs), inventory([name, *outputs]))

    netlist = write(f"{SYN}/attempts/0001/mapped.v", "controlled mapped netlist")
    publish(SYN, {"status": "GENERATED", "artifacts": {"netlist": netlist}}, outputs=[netlist])
    publish(f"{BASE}/sta", {"status": "PASS", "corners": {"typical": {
        "constraint_ok": True, "modes": {"setup": {"status": "PASS"}, "hold": {"status": "ADVISORY"}},
    }}}, [SYN])
    publish(f"{BASE}/power_estimate", {"status": "GENERATED", "stage": "post_syn",
                                       "activity_source": "primary_input_assumption"}, [SYN])
    gls = f"{BASE}/gls/smoke"
    power = f"{BASE}/power_analysis/smoke"
    dv = ("dv/rtl/functional", "dv/rtl/functional/scenario/smoke", f"dv/rtl/tb/{BUS}/cocotb")
    for key in dv:
        item = write(f"controlled/{key}/input.json", {})
        store.publish("accept", key, inventory([item]))
    publish(gls, {"status": "PASS", "test": "smoke", "checks": 31, "failed_checks": 0,
                  "inputs_applied": 18, "junit_cases": 1}, [SYN], accepted=dv)
    publish(power, {"status": "GENERATED", "workload": "smoke", "activity_source": "gate_vcd",
                    "annotated_percent": 0.3, "instance_power_model_review": "REVIEW"}, [SYN, gls])
    publish(f"{BASE}/fusion/smoke", {"status": "GENERATED", "workload": "smoke"},
            [SYN, power, f"{BASE}/sta"])
    # Only the native technology and RTL-closure boundaries are controlled.
    # The actual reader, Evidence verification and qualification policy execute.
    monkeypatch.setattr(ASICReader, "rtl_inputs", lambda self: (None, None, inventory(common), ()))
    monkeypatch.setattr(ASICReader, "current_rtl", lambda self: True)
    monkeypatch.setattr(ASICReader, "current_technology", lambda self, external=None: True)
    monkeypatch.setattr(asic, "accepted_technology", lambda store: SimpleNamespace(timing_corners={"typical": None}, platform="sky130hd"))
    return SimpleNamespace(run=run, store=store, publish=publish, netlist=run / netlist,
                           external=external_path, write=write)


@pytest.mark.component
def test_l3_optional_eqy_and_power_limitations(candidate):
    """A passing workload can qualify without claiming L2, EQY or power accuracy."""
    result = decide(candidate.run)
    assert result.status == "QUALIFIED", result.issues
    assert result.workload == "smoke"
    assert result.checks["EQY"].startswith("NOT_RUN")
    assert "0.3%" in result.checks["Power Analysis"]
    assert "power accuracy not qualified" in result.checks["Power Analysis"]
    assert "no L1/L2" in result.checks["Qualification scope"]
    assert result.report.relative_to(candidate.run).as_posix() == ".fx/qualification/L3/tlul/smoke/qualification.json"
    assert result.report.with_suffix(".sha256").is_file()
    before = {p: p.read_bytes() for p in candidate.run.rglob("*") if p.is_file()}
    assert decide(candidate.run, "show").status == "QUALIFIED"
    assert decide(candidate.run, "show", "other").status == "NOT_RUN"
    assert before == {p: p.read_bytes() for p in candidate.run.rglob("*") if p.is_file()}


@pytest.mark.component
@pytest.mark.parametrize("status", ["FAIL", "TIMEOUT", "BLOCKED"])
def test_l3_existing_negative_eqy_is_not_waived(candidate, status):
    """Optional EQY is not a mechanism to hide a recorded negative outcome."""
    assert decide(candidate.run).status == "QUALIFIED"
    candidate.publish(f"{BASE}/eqy", {"status": status}, [SYN])
    assert decide(candidate.run, "show").status == "STALE"
    result = decide(candidate.run)
    assert result.status == "FAILED" and result.checks["EQY"] == "FAIL"
    assert not result.report.with_suffix(".sha256").exists()


@pytest.mark.component
def test_l3_later_passing_eqy_changes_snapshot(candidate):
    """A later proof requires a new explicit decision even if it is successful."""
    assert decide(candidate.run).status == "QUALIFIED"
    candidate.publish(f"{BASE}/eqy", {"status": "PASS", "partitions": 2, "proven_partitions": 2}, [SYN])
    assert decide(candidate.run, "show").status == "STALE"
    assert decide(candidate.run).checks["EQY"].startswith("PASS")


@pytest.mark.component
@pytest.mark.parametrize("change", ["netlist", "external", "seal", "missing_gls", "constraint", "foreign_fusion"])
def test_l3_rejects_stale_missing_or_unbound_results(candidate, change):
    """Fail closed when required content, provenance or technical gates change."""
    assert decide(candidate.run).status == "QUALIFIED"
    if change == "netlist":
        candidate.netlist.write_text("changed netlist")
    elif change == "external":
        candidate.external.write_text("changed technology")
    elif change == "seal":
        candidate.store.stage_path(f"{BASE}/sta/execution").with_suffix(".sha256").write_text("invalid")
    elif change == "missing_gls":
        record = candidate.store.stage_path(f"{BASE}/gls/smoke/execution")
        record.unlink()
        record.with_suffix(".sha256").unlink()
    elif change == "constraint":
        candidate.publish(f"{BASE}/sta", {"status": "REVIEW"}, [SYN])
    elif change == "foreign_fusion":
        candidate.publish(f"{BASE}/fusion/smoke", {"status": "GENERATED", "workload": "smoke"}, [SYN])
    assert decide(candidate.run, "show").status == "STALE"
    assert decide(candidate.run).status == "FAILED"


def test_l3_requires_explicit_single_interface_and_safe_workload(tmp_path):
    """Reject unsafe names and avoid implying an all-interface L3 claim."""
    for bus, workload in (("all", "smoke"), (BUS, "../escape")):
        with pytest.raises(ValueError, match="L3 requires"):
            Qualification(QualifyRequest("show", tmp_path, "L3", bus, workload))


@pytest.mark.component
def test_l3_cli_explicit_level_and_saved_selectors(candidate, monkeypatch, capsys):
    """Reinspect L3 explicitly; the implicit level remains L1."""
    from flexsoc.interfaces.cli.main import FlexSoCCLI
    monkeypatch.delenv("FLEXSOC_ISOLATED", raising=False)
    monkeypatch.setenv("FLEXSOC_WS", str(candidate.run))
    cli = FlexSoCCLI()
    assert cli(["qualify", "--run", "--level", "L3", "--itf", BUS, "--test", "smoke", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "QUALIFIED"
    assert cli(["qualify", "--show"]) == 0
    default = json.loads(capsys.readouterr().out)
    assert (default["level"], default["status"]) == ("L1", "NOT_RUN")
    assert default["interfaces"] == [BUS]
    assert cli(["qualify", "--show", "--level", "L3"]) == 0
    observed = json.loads(capsys.readouterr().out)
    assert (observed["level"], observed["workload"], observed["status"]) == (
        "L3", "smoke", "QUALIFIED")
    assert observed["interfaces"] == [BUS]


@pytest.mark.component
def test_failed_l3_cli_preserves_decision_and_selectors(candidate, monkeypatch, capsys):
    """A negative L3 decision is inspectable without persisting its level."""
    from flexsoc.interfaces.cli.main import FlexSoCCLI

    monkeypatch.delenv("FLEXSOC_ISOLATED", raising=False)
    monkeypatch.setenv("FLEXSOC_WS", str(candidate.run))
    candidate.publish(f"{BASE}/sta", {"status": "REVIEW"}, [SYN])
    cli = FlexSoCCLI()
    assert cli(["qualify", "--run", "--level", "L3", "--itf", BUS, "--test", "smoke", "--json"]) == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out)["status"] == "FAILED"
    assert "qualification gates failed" in captured.err
    assert cli(["qualify", "--show"]) == 0
    default = json.loads(capsys.readouterr().out)
    assert (default["level"], default["status"]) == ("L1", "NOT_RUN")
    assert default["interfaces"] == [BUS]
    assert cli(["qualify", "--show", "--level", "L3"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert (result["level"], result["workload"], result["status"]) == ("L3", "smoke", "FAILED")
    assert result["interfaces"] == [BUS]
    # Invalid selections must not replace the valid saved interface/workload.
    assert cli(["qualify", "--show", "--level", "L3", "--itf", "all"]) == 1
    capsys.readouterr()
    assert cli(["qualify", "--show", "--level", "L3"]) == 0
    assert json.loads(capsys.readouterr().out) == result


@pytest.mark.component
def test_signoff_and_dashboard_optional_eqy(candidate):
    """The aggregate reflects existing outcomes, never creates a qualification."""
    from flexsoc.tasks.signoff.signoff import SignoffRequest
    from flexsoc.reporting.dashboard import qualification_review

    def aggregate():
        return SignoffTask(SignoffRequest(action="show", run_dir=candidate.run,
                                          interface=BUS, stage="post_syn", test="smoke")).run()

    result = aggregate()
    assert (result.status, result.freshness, result.integrity) == ("COMPLETE", "CLEAN", "VERIFIED")
    assert result.details["eqy"]["status"] == "NOT_RUN"
    assert "Optional" in result.details["eqy"]["reason"]
    assert decide(candidate.run, "show").status == "NOT_RUN"
    assert decide(candidate.run).status == "QUALIFIED"
    before = {p: p.read_bytes() for p in candidate.run.rglob("*") if p.is_file()}
    rows = qualification_review(candidate.run, BUS, ("smoke", "other"))["sections"][0]["rows"]
    assert [(r["workload"], r["status"]) for r in rows if r["level"] == "L3"] == [
        ("smoke", "QUALIFIED"), ("other", "NOT_RUN")]
    assert before == {p: p.read_bytes() for p in candidate.run.rglob("*") if p.is_file()}
    candidate.publish(f"{BASE}/eqy", {"status": "FAIL"}, [SYN])
    assert aggregate().status == "FAIL"
    candidate.publish(f"{BASE}/eqy", {"status": "PASS"}, [SYN])
    assert aggregate().status == "COMPLETE"
    candidate.store.stage_path(f"{BASE}/eqy/execution").with_suffix(".sha256").write_text("invalid")
    assert aggregate().status == "PARTIAL"
    assert aggregate().integrity == "CORRUPT"


@pytest.mark.component
def test_signoff_keeps_constraint_review_incomplete(candidate):
    """A STA review cannot be presented as complete signoff."""
    from flexsoc.tasks.signoff.signoff import SignoffRequest

    candidate.publish(f"{BASE}/sta", {"status": "REVIEW"}, [SYN])
    result = SignoffTask(SignoffRequest(action="show", run_dir=candidate.run,
                                        interface=BUS, stage="post_syn", test="smoke")).run()
    assert result.status == "PARTIAL"


PHYSICAL = f"impl/{BUS}"
ROUTED = f"signoff/post_impl/{BUS}"


def physical_observations(candidate, *, drc=0, overflow=0, hold="PASS", bind=True, checkpoint=True):
    """Publish controlled routed observations using the actual checkpoint plan."""
    from flexsoc.tasks.impl.impl import physical_phases

    attempt = f"{PHYSICAL}/attempts/0001"
    phases = physical_phases("sky130hd", "demo")
    outputs = []
    for phase in phases:
        phase["status"] = "COMPLETED"
        outputs.extend(candidate.write(f"{attempt}/{name}", "controlled native artifact")
                       for name in phase["checkpoints"])
    if not checkpoint:
        phases[0]["status"] = "FAILED"
    final = f"{attempt}/results/sky130hd/demo/base/6_final"
    canonical = candidate.write(f"{attempt}/demo.v", "controlled native artifact")
    outputs.append(canonical)
    artifacts = {kind: f"{final}.{kind}" for kind in ("sdc", "spef", "odb", "gds")}
    artifacts["netlist"] = canonical
    candidate.publish(PHYSICAL, {"status": "GENERATED", "attempt": attempt,
        "artifacts": artifacts, "phases": phases, "qor_metrics": {
            "metrics": {"route_drc_errors": drc}, "routing": {"total": {"overflow": overflow},
                "diagnostics": [{"severity": "WARNING", "code": "GRT-0243"}]}}}, [SYN], outputs=outputs)
    upstream = [SYN, PHYSICAL] if bind else [SYN]
    candidate.publish(f"{ROUTED}/sta", {"status": "PASS", "corners": {"typical": {
        "constraint_ok": True, "modes": {"setup": {"status": "PASS"}, "hold": {"status": hold}},
    }}}, upstream)
    candidate.publish(f"{ROUTED}/power_estimate", {"status": "GENERATED", "stage": "post_impl",
        "activity_source": "primary_input_assumption"}, upstream)
    gls, power = f"{ROUTED}/gls/smoke", f"{ROUTED}/power_analysis/smoke"
    dv = ("dv/rtl/functional", "dv/rtl/functional/scenario/smoke", f"dv/rtl/tb/{BUS}/cocotb")
    candidate.publish(gls, {"status": "PASS", "test": "smoke", "checks": 31, "failed_checks": 0,
        "inputs_applied": 18, "junit_cases": 1}, upstream, accepted=dv)
    candidate.publish(power, {"status": "GENERATED", "workload": "smoke", "activity_source": "gate_vcd",
        "annotated_percent": 80, "instance_power_model_review": "REVIEW"}, [*upstream, gls])
    candidate.publish(f"{ROUTED}/fusion/smoke", {"status": "GENERATED", "workload": "smoke"},
                      [*upstream, power, f"{ROUTED}/sta"])
    return artifacts


def l4_decide(candidate, action="run"):
    return QualifyTask(QualifyRequest(action, candidate.run, "L4", BUS, "smoke")).run()


@pytest.mark.component
def test_l4_scoped_routed_qualification(candidate, monkeypatch, capsys):
    """L4 requires routed evidence, not L3 or a claim of foundry signoff."""
    assert l4_decide(candidate).status == "FAILED"
    artifacts = physical_observations(candidate)
    result = l4_decide(candidate)
    assert result.status == "QUALIFIED", result.issues
    assert "GRT-0243" in result.checks["IMPL"]
    assert "no L1/L2/L3 or L5" in result.checks["Qualification scope"]
    assert result.checks["EQY"].startswith("NOT_RUN")
    assert decide(candidate.run, "show").status == "NOT_RUN"
    assert l4_decide(candidate, "show").status == "QUALIFIED"
    from flexsoc.interfaces.cli.main import FlexSoCCLI
    monkeypatch.delenv("FLEXSOC_ISOLATED", raising=False)
    monkeypatch.setenv("FLEXSOC_WS", str(candidate.run))
    cli = FlexSoCCLI()
    assert cli(["qualify", "--run", "--level", "L4", "--itf", BUS, "--test", "smoke", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["level"] == "L4"
    assert cli(["qualify", "--show"]) == 0
    default = json.loads(capsys.readouterr().out)
    assert (default["level"], default["status"]) == ("L1", "NOT_RUN")
    assert default["interfaces"] == [BUS]
    assert cli(["qualify", "--show", "--level", "L4"]) == 0
    observed = json.loads(capsys.readouterr().out)
    assert (observed["level"], observed["workload"], observed["status"]) == (
        "L4", "smoke", "QUALIFIED")
    assert observed["interfaces"] == [BUS]
    # Altering the physical GDS invalidates the previously issued decision.
    (candidate.run / artifacts["gds"]).write_text("changed layout")
    assert l4_decide(candidate, "show").status == "STALE"


@pytest.mark.component
@pytest.mark.parametrize("options,gate", [({"drc": None}, "IMPL"), ({"drc": 1}, "IMPL"),
    ({"overflow": 1}, "IMPL"), ({"overflow": None}, "IMPL"), ({"hold": "ADVISORY"}, "STA"),
    ({"bind": False}, "STA"), ({"checkpoint": False}, "IMPL")])
def test_l4_rejects_missing_or_negative_physical_evidence(candidate, options, gate):
    """Never infer zero violations, waive routed hold or trust foreign analyses."""
    physical_observations(candidate, **options)
    result = l4_decide(candidate)
    assert result.status == "FAILED" and result.checks[gate] == "FAIL"
    assert not result.report.with_suffix(".sha256").exists()


@pytest.mark.component
def test_l4_optional_eqy_not_a_waiver(candidate):
    physical_observations(candidate)
    assert l4_decide(candidate).status == "QUALIFIED"
    candidate.publish(f"{ROUTED}/eqy", {"status": "FAIL"}, [SYN, PHYSICAL])
    assert l4_decide(candidate, "show").status == "STALE"
    result = l4_decide(candidate)
    assert result.status == "FAILED" and result.checks["EQY"] == "FAIL"


@pytest.mark.parametrize("level", ["L3", "L4"])
def test_asic_package_scope_and_inventory(candidate, tmp_path, level):
    """Publish the exact controlled ASIC closure, not an implied L2 release."""
    from flexsoc.tasks.core.package.package import PackageRequest, PackageTask
    from flexsoc.tasks.core.package.release import Release

    if level == "L4":
        physical_observations(candidate)
        result = l4_decide(candidate)
    else:
        result = decide(candidate.run)
    assert result.status == "QUALIFIED"
    saved = PackageTask(PackageRequest("save", candidate.run, library=tmp_path / "library",
                                       level=level, interface=BUS, test="smoke")).run()
    release = Release(saved.path)
    assert saved.workload == release.manifest["workload"] == "smoke"
    assert release.manifest["level"] == level
    assert release.manifest["attestation"].endswith(f"{level}/{BUS}/smoke/qualification.json")
    with pytest.raises(ValueError, match="does not match"):
        PackageTask(PackageRequest("load", tmp_path / "wrong", saved.path, test="other")).run()
    restored = tmp_path / "restored"
    loaded = PackageTask(PackageRequest("load", restored, saved.path)).run()
    assert loaded.workload == "smoke"
    for name, digest in release.manifest["files"].items():
        assert EvidenceStore.sha256(restored / name) == digest
    # A rewritten manifest cannot silently change the attestation workload.
    manifest_path = saved.path / ".fx/manifest.json"
    manifest = release.manifest
    manifest["workload"] = "../foreign"
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="workload"):
        Release(saved.path)
