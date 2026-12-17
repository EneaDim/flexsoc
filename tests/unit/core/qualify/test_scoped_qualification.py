"""Exercise scoped release policy at the recorded-result boundary, without EDA."""
import json
from pathlib import Path

import pytest
from tests.support.cli import CLIClient

from flexsoc.tasks.core.evidence.evidence import EvidenceTask, EvidenceRequest
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.core.qualify.qualify import QualifyTask, QualifyRequest, Qualification
from flexsoc.tasks.core.package.package import PackageTask, PackageRequest
from flexsoc.tasks.core.package.release import Release
from flexsoc.tasks.core.qualify import l2


from tests.support.l1 import write

def record(run, stage, inputs, outputs=()):
    """Seal the controlled inputs/outputs through real generic Evidence."""
    EvidenceTask(EvidenceRequest(run, "record" if outputs else "accept", stage,
                                 {name: run / name for name in inputs},
                                 {name: run / name for name in outputs})).run()


def qualify(run, level="L1", bus="axi_lite", action="run"):
    """Exercise the actual scoped qualification Task."""
    return QualifyTask(QualifyRequest(action, run, level, bus)).run()


def test_l2_missing_is_not_pass(common, tmp_path):
    """L1 alone never authorizes a hardware release; unselected interfaces are absent."""
    cli = CLIClient()
    args = ("--ws", common, "--itf", "axi_lite", "--isolated", "--json")
    assert cli.execute("qualify", "--run", "--level", "L1", *args).require().json()["status"] == "QUALIFIED"
    rejected = cli.execute("qualify", "--run", "--level", "L2", *args)
    assert rejected.exit_code != 0
    result = rejected.json()
    assert result["status"] == "FAILED" and result["checks"]["Common / L1"] == "PASS"
    assert result["checks"]["axi_lite / Formal"] == "FAIL"
    assert result["checks"]["axi_lite / Coverage"] == "FAIL"
    assert not any(key.startswith(("reg_iface /", "tlul /")) for key in result["checks"])
    assert not Path(result["report"]).with_suffix(".sha256").exists()
    denied = cli.execute("package", "--save", "--library", tmp_path / "lib", "--level", "L2", *args)
    assert denied.exit_code != 0 and "no valid L2" in denied.stderr


@pytest.mark.component
def test_l2_publication_and_verified_reload(common, tmp_path, monkeypatch):
    """Exercise sealing/packaging using an injected evaluator, not claimed EDA evidence."""
    run = common
    assert qualify(run).status == "QUALIFIED"
    l1 = Qualification(QualifyRequest("show", run, "L1", "axi_lite"))
    local = l1.read_json(l1.path)["files"]
    source = write(run, "design/rtl/interfaces/axi_lite/tiny.sv", "module tiny; endmodule")
    other = write(run, "design/rtl/interfaces/tlul/tiny.sv", "module tiny; endmodule")
    external = tmp_path / "external.sv"
    external.write_text("module vendor; endmodule")
    evidence = EvidenceStore(run)

    def evaluate(task):
        """Controlled successful gate boundary for package unit tests only."""
        assert task.interfaces == ("axi_lite",)
        files = dict(local)
        for path in (l1.path, l1.seal, source):
            files[path.relative_to(run).as_posix()] = evidence.sha256(path)
        return {"axi_lite / Formal": "PASS"}, [], files, {str(external): evidence.sha256(external)}

    monkeypatch.setattr(l2.L2Policy, "evaluate", lambda self: evaluate(self.qualification))
    checkpoint = tmp_path / "checkpoint"
    PackageTask(PackageRequest("save", run, library=checkpoint, level="L1", interface="axi_lite")).run()
    decision = qualify(run, "L2")
    assert decision.status == "QUALIFIED"
    with pytest.raises(FileExistsError):
        PackageTask(PackageRequest("save", run, library=checkpoint, level="L2", interface="axi_lite")).run()
    with pytest.raises(ValueError, match="different identity or scope"):
        PackageTask(PackageRequest("save", run, library=checkpoint, force=True, level="L2", interface="axi_lite")).run()
    library = tmp_path / "library"
    release = PackageTask(PackageRequest("save", run, library=library, level="L2", interface="axi_lite")).run()
    assert release.path.name == "1.0.0"
    manifest = Release(release.path).manifest
    assert source.relative_to(run).as_posix() in manifest["files"]
    assert other.relative_to(run).as_posix() not in manifest["files"]
    assert str(external) in manifest["external_files"]
    assert l1.path.relative_to(run).as_posix() in manifest["files"]
    imported = PackageTask(PackageRequest("load", tmp_path / "imported", release.path)).run()
    assert imported.qualification == "QUALIFIED"
    restored = qualify(imported.path, "L2", action="show")
    assert restored.status == "QUALIFIED"
    assert restored.report == imported.path / ".fx/qualification/L2/axi_lite/qualification.json"
    assert restored.report.is_file() and restored.report.with_suffix(".sha256").is_file()
    assert not (imported.path / ".fx/qualification/L2/qualification.json").exists()
    other.write_text("unselected source change")
    assert qualify(run, "L2", action="show").status == "QUALIFIED"
    external.write_text("changed external dependency")
    assert qualify(run, "L2", action="show").status == "STALE"


@pytest.mark.component
def test_cli_scope_and_workflow(common, tmp_path, monkeypatch, capsys):
    """The real CLI exposes both levels and the script selects only one interface."""
    from flexsoc.interfaces.cli.main import FlexSoCCLI
    from scripts import run_ip_flow as runner

    cli = FlexSoCCLI()
    assert cli(["qualify", "--run", "--level", "l1", "--itf", "axi_lite", "--ws", str(common), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["interfaces"] == ["axi_lite"]
    args = runner.parse_args(["--profile", "multi", "--itf", "axi_lite", "--run", str(tmp_path / "new")])
    assert args.itf == "axi_lite"
    calls = []
    flow = runner.IPFlowRunner()
    monkeypatch.setattr(flow, "author_fixture", lambda *a, **k: None)
    monkeypatch.setattr(flow, "execute", lambda *a: calls.append(a))
    flow.run_rtl(common, "multi", True, cdc=True, rdc=True, interfaces=("axi_lite",))
    assert {call[call.index("--itf") + 1] for call in calls if "--itf" in call} == {"axi_lite"}


@pytest.mark.component
@pytest.mark.parametrize("with_dft", [False, True])
def test_l2_gate_composition(common, tmp_path, monkeypatch, with_dft):
    """Check every L2 gate with controlled producer observations and real Evidence."""
    from types import SimpleNamespace as NS
    from pathlib import Path

    run, bus = common, "axi_lite"
    if with_dft:
        plan = run / "spec/testplan.yaml"
        plan.write_text(plan.read_text() + "  - id: TP-DFT\n    requirements: [REQ-001]\n"
                        "    qualification_level: L2\n    qualification_gates: [dft]\n")
        cli = CLIClient()
        cli.execute("spec", "--validate", "--ws", run, "--isolated").require()
        cli.execute("trace", "--run", "--level", "L1", "--ws", run, "--isolated").require()
    assert qualify(run).status == "QUALIFIED"
    src = write(run, "design/rtl/core/tiny_core.sv", "module tiny_core; endmodule")
    checker = write(run, "dv/rtl/formal/vip/check.sv", "controlled checker")
    package = write(run, "dv/rtl/functional/scenarios/__init__.py", "")
    scenario = write(run, "dv/rtl/functional/scenarios/smoke.py", "def build():\n    pass\n")
    for stage, path in (("design/rtl", src), ("dv/rtl/formal/accepted", checker),
                        ("dv/rtl/functional", scenario), ("dv/rtl/functional/scenario/smoke", scenario),
                        (f"dv/rtl/tb/{bus}/cocotb", scenario), (f"design/rtl/sdc/{bus}", src)):
        inputs = [path.relative_to(run).as_posix()]
        if stage == "dv/rtl/functional" or stage.endswith("/scenario/smoke"):
            inputs.append(package.relative_to(run).as_posix())
        if stage.endswith("/scenario/smoke"):
            inputs.append("design/model/tiny_model.py")
        record(run, stage, inputs)
    for stage in (f"design/rtl/interfaces/{bus}", f"design/rtl/flist/{bus}",
                  f"design/rtl/graph/{bus}", f"design/rtl/sdc/{bus}/execution", f"dv/rtl/coverage/{bus}"):
        output = f"controlled/{stage}/result.json"
        write(run, output, {"status": "controlled"})
        record(run, stage, (src.relative_to(run).as_posix(),), (output,))
    review = {"status": "PASS", "ledger_state": "MISSING"}
    for scope in ("cdc", "rdc"):
        output = f"dv/rtl/{scope}/{bus}/summary.json"
        path = write(run, output, {"status": "controlled"})
        record(run, f"dv/rtl/{scope}/{bus}", (), (output,))
        result = NS(freshness="CLEAN", integrity="VERIFIED", upstream="CLEAN", technical_status="PASS",
                    summary=path, review=review if scope == "cdc" else dict(review))
        # These are controlled reader observations; native crossing tests exercise the real decoder.
        if scope == "cdc":
            cdc = vars(result)
        else:
            rdc = vars(result)
    observations = {"cdc": cdc, "rdc": rdc}
    if with_dft:
        shift = "design/rtl/sdc/shift/tiny.sdc"
        write(run, shift, "create_clock -name shift -period 10 [get_ports clk_i]\n")
        output = f"dv/rtl/dft/{bus}/summary.json"
        path = write(run, output, {"status": "controlled"})
        record(run, f"dv/rtl/dft/{bus}", (shift,), (output,))
        dft = dict(freshness="CLEAN", integrity="VERIFIED", upstream="CLEAN",
                   technical_status="PASS", summary=path, review=dict(review),
                   details={"analysis": "PRE_SCAN_SHIFT_SCREENING",
                            "sdc": {"path": shift, "bindings": [{"domain": "clk", "status": "BOUND_PRIMARY"}]},
                            "clock_partitions": [["clk", "posedge"]]})
        observations["dft"] = dft
        monkeypatch.setattr(l2, "DftResult", NS)
    monkeypatch.setattr(l2, "CrossingRecord", lambda request, scope: NS(inspect=lambda: observations[scope]))
    monkeypatch.setattr(l2, "CdcResult", NS)
    monkeypatch.setattr(l2, "RdcResult", NS)
    closure = write(run, "controlled/filelist.json", {"sources": {str(src): "controlled"}, "includes": {}})
    monkeypatch.setattr(l2, "Filelist", lambda *a: NS(
        inspect=lambda: NS(status="CLEAN", sources=(src,), includes=()),
        manifest=closure, source_paths=lambda: NS(resolve=Path)))
    monkeypatch.setattr(l2, "Graph", lambda *a: NS(inspect=lambda: NS(status="CLEAN")))
    monkeypatch.setattr(l2, "Sdc", lambda *a: NS(inspect=lambda *a: NS(status="GENERATED", authored_evidence="CLEAN", execution_evidence="CLEAN", issues=())))
    lint = write(run, f"dv/rtl/lint/{bus}/summary.json", {"outputs_sha256": {}})
    write(run, lint.with_suffix(".sha256").relative_to(run).as_posix(), "controlled seal")
    monkeypatch.setattr(l2, "LintRecords", lambda *a: NS(inspect=lambda: NS(records=[{"status": "PASS", "counts": {"P0": 0}}])))
    formal = {"acceptance": "ELIGIBLE", "targets": [], "records": []}
    for mode in ("prove", "cover"):
        output = f"dv/rtl/formal/results/{bus}/csr_top/{mode}/summary.json"
        write(run, output, {"status": "controlled"})
        record(run, f"dv/rtl/formal/{bus}/csr_top/{mode}", (), (output,))
        formal["records"].append({"mode": mode, "target": "csr_top", "dependencies": {}, "tools": {}})

    def formal_boundary(request):
        """Check selection at the existing controlled policy-test boundary."""
        assert request.scope == "csr" and request.interface == bus
        return NS(result=lambda: NS(as_dict=lambda: formal), dependency_paths=lambda *args: NS(resolve=Path))

    monkeypatch.setattr(l2, "FormalVerification", formal_boundary)
    execution = f"dv/rtl/functional/interfaces/{bus}/results/smoke/run.json"
    write(run, execution, {"status": "PASS", "exit_code": 0, "interface": bus, "test": "smoke", "checks_executed": 1, "checks_failed": 0})
    execution_inputs = (scenario.relative_to(run).as_posix(), package.relative_to(run).as_posix(), "design/model/tiny_model.py")
    execution_stage = f"dv/rtl/functional/execution/{bus}/smoke"
    record(run, execution_stage, execution_inputs, (execution,))
    coverage = NS(status="VERIFIED", summary={"scenarios": ["smoke"], "points": [{"hits": 1}], "total": {"percent": 100}})
    monkeypatch.setattr(l2, "Coverage", lambda *a: NS(summary=lambda: coverage))
    from flexsoc.tasks.core.trace.trace import TraceTask, TraceRequest

    assert qualify(run, "L2").checks[f"{bus} / RTL tests / Trace"] == "FAIL"
    # The existing controlled policy snapshot exercises the real Trace gate;
    # native simulator behavior is covered in the progressive E2E workflow.
    trace = TraceTask(TraceRequest("run", run, "L2", bus))
    assert trace.run().scenarios == {"smoke": "PASS"}
    result = qualify(run, "L2")
    assert result.status == "QUALIFIED", result.issues
    assert len(result.checks) == (14 if with_dft else 12)
    if with_dft:
        assert result.checks[f"{bus} / DFT"] == result.checks[f"{bus} / Testplan TP-DFT"] == "PASS"
        inventory = json.loads(result.report.read_text())["files"]
        assert f"dv/rtl/dft/{bus}/summary.json" in inventory and shift in inventory
        # No missing, stale, open, or unbound shift result can close this allocation.
        for change in ({"freshness": "MISSING", "technical_status": "NOT_RUN"},
                       {"freshness": "STALE"}, {"integrity": "INVALID"},
                       {"review": {"status": "OPEN"}}, {"technical_status": "FAIL", "review": {"status": "FAIL"}},
                       {"details": {}}, {"details": {**dft["details"], "clock_partitions": [["other", "posedge"]]}}):
            observations["dft"] = {**dft, **change}
            rejected = qualify(run, "L2")
            assert rejected.status == "FAILED"
            assert rejected.checks[f"{bus} / DFT"] == rejected.checks[f"{bus} / Testplan TP-DFT"] == "FAIL"
        observations["dft"] = dft
        # An unsealed shift input or an edited constraint cannot qualify either.
        record(run, f"dv/rtl/dft/{bus}", (), (f"dv/rtl/dft/{bus}/summary.json",))
        assert qualify(run, "L2").checks[f"{bus} / DFT"] == "FAIL"
        record(run, f"dv/rtl/dft/{bus}", (shift,), (f"dv/rtl/dft/{bus}/summary.json",))
        assert qualify(run, "L2").status == "QUALIFIED"
        original_shift = (run / shift).read_text()
        (run / shift).write_text(original_shift + "# changed mode\n")
        assert qualify(run, "L2", action="show").status == "STALE"
        assert qualify(run, "L2").checks[f"{bus} / DFT"] == "FAIL"
        (run / shift).write_text(original_shift)
        assert qualify(run, "L2").status == "QUALIFIED"
    else:
        assert f"{bus} / DFT" not in result.checks
    assert trace.trace.path.relative_to(run).as_posix() in json.loads(result.report.read_text())["files"]
    original = (run / execution).read_bytes()
    record_data = json.loads(original)
    record_data["checks_executed"] = 0
    write(run, execution, record_data)
    record(run, execution_stage, execution_inputs, (execution,))
    assert TraceTask(TraceRequest("show", run, "L2", bus)).run().freshness == "STALE"
    assert qualify(run, "L2", action="show").status == "STALE"
    assert trace.run().scenarios == {"smoke": "INVALID"}
    assert qualify(run, "L2").checks[f"{bus} / RTL tests / Trace"] == "FAIL"
    (run / execution).write_bytes(original)
    record(run, execution_stage, execution_inputs, (execution,))
    assert trace.run().scenarios == {"smoke": "PASS"}
    result = qualify(run, "L2")
    assert result.status == "QUALIFIED", result.issues
    assert qualify(run, bus=bus, action="show").status == "QUALIFIED"
    assert "CSR ELIGIBLE" in result.checks[f"{bus} / Formal"]
    assert json.loads(result.report.read_text())["policy"] == "flexsoc-l2-v4"
    assert qualify(run, "L2", action="show").status == "QUALIFIED"
    review["status"] = "OPEN"
    assert qualify(run, "L2", action="show").status == "STALE"
    review["status"] = "PASS"
    formal["acceptance"] = "NOT_ELIGIBLE"
    coverage.status = "STALE"
    result = qualify(run, "L2")
    assert result.status == "FAILED" and result.checks[f"{bus} / Formal"] == result.checks[f"{bus} / Coverage"] == "FAIL"


@pytest.mark.component
def test_unknown_model_status_is_not_coverage(common):
    """A semantically invalid controlled result cannot pass a trace allocation."""
    from flexsoc.tasks.core.trace.trace import TraceRequest, TraceTask

    run = common
    result = "dv/model/results/summary.json"
    data = json.loads((run / result).read_text())
    data["cases"][next(iter(data["cases"]))] = "UNKNOWN"
    write(run, result, data)
    record(run, "dv/model", ("design/model/tiny_model.py", "dv/model/tiny_model_tests.py"), (result,))
    trace = TraceTask(TraceRequest("run", run)).run()
    assert trace.rows[0]["model_cases"] == {"test_tiny": "INVALID"}
    assert qualify(run).status == "FAILED"
