"""Read existing RTL stage results for an explicitly selected L2 release."""
from pathlib import Path

from flexsoc.tasks.config.context import Workspace, repository_root

from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.design.rtl.flist.flist import Filelist
from flexsoc.tasks.design.rtl.graph.graph import Graph
from flexsoc.tasks.design.rtl.sdc.sdc import Sdc, SdcRequest
from flexsoc.tasks.dv.rtl.lint.lint import LintRecords, LintRequest
from flexsoc.tasks.dv.rtl.cdc.cdc import CdcResult, CdcRequest
from flexsoc.tasks.dv.rtl.rdc.rdc import RdcResult, RdcRequest
from flexsoc.tasks.dv.rtl.dft.dft import DftResult, DftRequest
from flexsoc.tasks.dv.rtl.formal import formal as formal_module
from flexsoc.tasks.dv.rtl.formal.formal import FormalVerification, FormalRequest
from flexsoc.tasks.dv.rtl.functional.contract import RTLTestsRequest
from flexsoc.tasks.dv.rtl.functional.verification import RTLVerification
from flexsoc.tasks.dv.rtl.crossing.records import CrossingRecord
from flexsoc.tasks.core.trace.trace import Trace, TraceRequest
from flexsoc.tasks.spec.documents import L2_GATE_LABELS, qualification_gates
from flexsoc.tasks.dv.rtl.functional.coverage import Coverage, CoverageRequest


class L2Policy:
    """Evaluate mandatory and explicitly allocated L2 gates with an exact inventory."""

    def __init__(self, qualification):
        """Select the workspace and scope without running any producer."""
        self.qualification = qualification
        self.run = qualification.run_dir
        self.evidence = EvidenceStore(self.run)
        self.checks, self.issues, self.files, self.external = {}, [], {}, {}

    def add(self, path, identity=None):
        """Track one current regular file in the release or external inventory."""
        path = Path(path)
        if not path.is_absolute():
            path = self.run / path
        if path.is_relative_to(self.run):
            self.evidence.checked_file(path.relative_to(self.run).as_posix())
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"missing or unsafe artifact: {path}")
        digest = self.evidence.sha256(path)
        if path.is_relative_to(self.run):
            if not path.resolve().is_relative_to(self.run):
                raise ValueError(f"unsafe workspace artifact: {path}")
            self.files[path.relative_to(self.run).as_posix()] = digest
        else:
            self.external[identity or str(path)] = digest

    def track(self, stage, state="RECORDED", *, required=()):
        """Require current sealed evidence and track its complete local closure."""
        entry = self.evidence.inspect_one(stage)
        if (entry.state, entry.freshness, entry.integrity) != (state, "CLEAN", "VERIFIED"):
            raise ValueError(f"{stage}: expected {state}/CLEAN/VERIFIED")
        if not set(required) <= set(entry.outputs):
            raise ValueError(f"{stage}: required results not sealed")
        for name, digest in {**entry.inputs, **entry.outputs}.items():
            self.add(name)
            if self.files[name] != digest:
                raise ValueError(f"{stage}: artifact changed during qualification: {name}")
        self.add(entry.record)
        self.add(entry.record.with_suffix(".sha256"))
        return entry

    def gate(self, label, operation):
        """Collect failures independently so the user sees all blockers."""
        try:
            detail = operation()
            self.checks[label] = detail or "PASS"
        except (ValueError, OSError, KeyError, TypeError, RuntimeError, ImportError) as exc:
            self.checks[label] = "FAIL"
            self.issues.append(f"{label}: {exc}")

    def evaluate(self):
        """Return gate outcomes and exact dependencies, never run producers."""
        from flexsoc.tasks.core.qualify.qualify import Qualification, QualifyRequest

        # Each evaluation owns a fresh inventory; never retain an earlier decision.
        self.checks, self.issues, self.files, self.external = {}, [], {}, {}
        qualifier = self.qualification
        run = self.run
        project = repository_root()
        evidence = self.evidence
        checks, issues, files, external = self.checks, self.issues, self.files, self.external

        def l1():
            """Require the current sealed L1 decision for the identical scope."""
            attestation = Qualification(QualifyRequest("show", run, "L1", qualifier.request.interface))
            decision = attestation.inspect()
            if decision.status != "QUALIFIED":
                raise ValueError("a current L1 attestation for the same scope is required")
            files.update(attestation.read_json(attestation.path)["files"])
            self.add(attestation.path)
            self.add(attestation.seal)

        self.gate("Common / L1", l1)
        def accepted(stage):
            """Check the existing accepted inputs without writing acceptance."""
            self.track(stage, "ACCEPTED")

        self.gate("Common / RTL core", lambda: accepted("design/rtl"))
        try:
            settings = qualifier.read_json(Workspace(run).metadata / "settings.json")
            has_csr = bool(settings.get("csr_banks")) or (run / "design/rtl/csr" / f"{settings['name']}.hjson").is_file()
        except (ValueError, OSError, KeyError, TypeError) as exc:
            checks["Common / Config"] = "FAIL"
            issues.append(f"Config: {exc}")
            has_csr = False
        if has_csr:
            for stage, state in (("design/rtl/csr", "ACCEPTED"), ("design/rtl/csr/rtl", "RECORDED"),
                                 ("design/rtl/csr/py", "RECORDED")):
                self.gate("Common / " + stage, lambda stage=stage, state=state: self.track(stage, state) and "PASS")
        # Optional CSR distribution views are not prerequisites for a proof. Ship
        # them only when their existing generation Evidence is current.
        if has_csr:
            for action in ("sw", "doc", "export"):
                stage = f"design/rtl/csr/{action}"
                entry = evidence.inspect_one(stage)
                if (entry.state, entry.freshness, entry.integrity) == ("RECORDED", "CLEAN", "VERIFIED"):
                    self.gate("Optional / " + stage, lambda stage=stage: self.track(stage) and "PASS")
                else:
                    checks["Optional / " + stage] = "NOT_INCLUDED"
        self.gate("Common / Formal sources", lambda: accepted("dv/rtl/formal/accepted"))
        self.gate("Common / RTL scenarios", lambda: accepted("dv/rtl/functional"))
        for bus in qualifier.interfaces:
            trace_rows = ()

            def graph():
                """Require the current elaborated source closure."""
                filelist = Filelist(run, bus)
                closure = filelist.inspect()
                result = Graph(run, bus).inspect()
                if closure.status != "CLEAN" or result.status != "CLEAN":
                    raise ValueError(f"Filelist={closure.status}, Graph={result.status}")
                for stage in (f"design/rtl/interfaces/{bus}", f"design/rtl/flist/{bus}", f"design/rtl/graph/{bus}"):
                    self.track(stage)
                roots = filelist.source_paths()
                manifest = qualifier.read_json(filelist.manifest)
                for name in (*manifest["sources"], *manifest["includes"]):
                    self.add(roots.resolve(name), name)

            def sdc():
                """Check recorded constraints without regenerating them."""
                result = Sdc(SdcRequest("summary", run, bus)).inspect("summary")
                if (result.authored_evidence, result.execution_evidence) != ("CLEAN", "CLEAN") or result.status not in {"PARTIAL", "GENERATED"}:
                    raise ValueError("SDC not current or generated")
                if any(issue.get("severity", "").lower() == "error" for issue in result.issues):
                    raise ValueError("SDC errors remain")
                self.track(f"design/rtl/sdc/{bus}", "ACCEPTED")
                self.track(f"design/rtl/sdc/{bus}/execution")
                return f"PASS ({result.status}; structural, not STA)"

            def lint():
                """Check the existing Slang diagnostics and seal."""
                # Lint validate checks the existing seal and recorded outputs only.
                result = LintRecords(LintRequest(project, run, "validate", bus, "slang")).inspect()
                if len(result.records) != 1 or result.records[0]["status"] != "PASS":
                    raise ValueError("Slang lint execution not successful")
                stage = f"dv/rtl/lint/{bus}/slang"
                if evidence.inspect_one(stage).state == "RECORDED":
                    self.track(stage, required=(f"{stage}/summary.json",))
                else:
                    # Historical releases retain their original sealed layout.
                    path = run / f"dv/rtl/lint/{bus}/summary.json"
                    for artifact in (path, path.with_suffix(".sha256")):
                        self.add(artifact)
                    for name in qualifier.read_json(path)["outputs_sha256"]:
                        if name.startswith(f"dv/rtl/lint/{bus}/slang/"):
                            self.add(name)
                counts = result.records[0]["counts"]
                return "PASS (execution; " + ", ".join(f"{key}={value}" for key, value in counts.items()) + ")"

            def crossing(scope, result_type, request):
                """Require current structural analysis and engineering closure."""
                result = result_type(**CrossingRecord(request("summary", run, bus), scope).inspect())
                if (result.freshness, result.integrity, result.upstream) != ("CLEAN", "VERIFIED", "CLEAN") or result.review["status"] not in {"PASS", "PASS_REVIEWED"}:
                    raise ValueError(f"{scope.upper()} technical/review closure: {result.technical_status}/{result.review['status']}")
                if scope == "dft":
                    # A review cannot substitute for explicit, observed shift-clock intent.
                    details = result.details
                    intent = details.get("sdc", {})
                    declared = {row["domain"] for row in intent.get("bindings", ())
                                if row["status"] == "BOUND_PRIMARY"}
                    observed = {domain for domain, _ in details.get("clock_partitions", ())}
                    if (details.get("analysis") != "PRE_SCAN_SHIFT_SCREENING" or
                            not intent.get("path") or not declared & observed):
                        raise ValueError("DFT requires an explicit shift SDC bound to an observed clock partition")
                stage = f"dv/rtl/{scope}/{bus}"
                entry = self.track(stage, required=(result.summary.relative_to(run).as_posix(),))
                if scope == "dft" and intent["path"] not in entry.inputs:
                    raise ValueError("DFT shift SDC is not sealed in the analysis inputs")
                if result.review["status"] == "PASS_REVIEWED" or result.review["ledger_state"] == "VERIFIED":
                    self.track(stage + "/reviews")
                return result.review["status"]

            def formal():
                """Inspect existing CSR proof eligibility and provenance."""
                verification = FormalVerification(FormalRequest(project, run, "summary", bus, scope="csr"))
                result = verification.result().as_dict()
                if result["acceptance"] != "ELIGIBLE":
                    reasons = [f"{t['target']}: {', '.join(t['issues'])}" for t in result["targets"] if t["issues"]]
                    reasons.extend(sorted({str(r.get("freshness_diagnostic") or r["diagnostic"])
                                           for r in result["records"]
                                           if r.get("freshness_diagnostic") or r.get("diagnostic")}))
                    raise ValueError("; ".join(reasons) or "no eligible formal targets")
                for record in result["records"]:
                    if record["mode"] not in {"prove", "cover"}:
                        continue
                    stage = f"dv/rtl/formal/{bus}/{record['target']}/{record['mode']}"
                    self.track(stage, required=(f"{stage.replace('dv/rtl/formal/', 'dv/rtl/formal/results/', 1)}/summary.json",))
                    roots = verification.dependency_paths(bus, record)
                    for name, digest in record["dependencies"].items():
                        path = roots.resolve(name)
                        if path == Path(formal_module.__file__).resolve():
                            # Formal inspection has verified a changed producer against
                            # the current native plan; its old hash is provenance only.
                            self.add(path, name)
                            continue
                        self.add(path, name)
                        actual = files[path.relative_to(run).as_posix()] if path.is_relative_to(run) else external[name]
                        if actual != digest:
                            raise ValueError(f"formal dependency changed: {name}")
                    for name, tool in record["tools"].items():
                        path = verification.current_tool(name)
                        if path is None:
                            raise ValueError(f"missing formal executable: {name}")
                        self.add(path)
                        actual = files[path.relative_to(run).as_posix()] if path.is_relative_to(run) else external[str(path)]
                        if actual != tool["sha256"]:
                            raise ValueError(f"formal executable changed: {path}")
                return "PASS (CSR ELIGIBLE; authored IP proofs outside L2 scope)"

            def functional():
                """Consume the sealed functional trace without running a producer."""
                nonlocal trace_rows
                result = Trace(TraceRequest("summary", run, "L2", bus)).inspect()
                if (result.freshness, result.integrity) != ("CLEAN", "VERIFIED"):
                    raise ValueError("L2 Trace is not current and verified; run fx trace --run --level L2 --itf " + bus)
                trace_rows = result.rows
                if result.issues:
                    raise ValueError("; ".join(result.issues))
                self.track(f"trace_l2/{bus}", required=(result.report.relative_to(run).as_posix(),))
                self.add(Path(__file__).parents[1] / "trace/trace.py")
                self.add(Path(__file__).parents[2] / "spec/documents.py")
                return f"PASS ({len(result.scenarios)} scenarios; current L2 Trace)"

            def coverage():
                """Require measured coverage of every accepted scenario."""
                result = Coverage(CoverageRequest(project, run, "summary", bus)).summary()
                names = set(RTLVerification(RTLTestsRequest("summary", run, interface=bus)).names())
                if result.status != "VERIFIED" or not names or set(result.summary["scenarios"]) != names or not result.summary["points"]:
                    raise ValueError("current measured coverage for every RTL scenario required")
                self.track(f"dv/rtl/coverage/{bus}")
                return f"PASS (measured {result.summary['total']['percent']}%; no numerical threshold specified)"

            for label, operation in (("Graph / Filelist", graph), ("SDC", sdc), ("Lint", lint),
                                     ("CDC", lambda: crossing("cdc", CdcResult, CdcRequest)),
                                     ("RDC", lambda: crossing("rdc", RdcResult, RdcRequest)),
                                     ("Formal", formal), ("RTL tests / Trace", functional), ("Coverage", coverage)):
                self.gate(f"{bus} / {label}", operation)
            # DFT is opt-in. The sealed Trace determines the selected interface's allocation.
            if any("dft" in row.get("qualification_gates", ()) for row in trace_rows):
                self.gate(f"{bus} / DFT", lambda: crossing("dft", DftResult, DftRequest))
            # Resolve allocations only after evaluating the actual selected gates.
            # Trace itself never claims that deferred qualification rows have passed.
            for row in trace_rows:
                gates = qualification_gates(row.get("qualification_gates"), row["level"], row["testplan"])
                if not gates:
                    continue
                label = f"{bus} / Testplan {row['testplan']}"
                states = {name: checks.get(f"{bus} / {L2_GATE_LABELS[name]}", "NOT_RUN")
                          for name in gates}
                failed = {name: state for name, state in states.items()
                          if state not in {"PASS", "PASS_REVIEWED"} and not state.startswith("PASS (")}
                # A row with any RTL allocation also needs passing functional results.
                if any(state != "PASS" for state in row["rtl_results"].values()):
                    failed["rtl_tests"] = "NOT_VERIFIED"
                if failed:
                    checks[label] = "FAIL"
                    issues.append(f"{label}: " + ", ".join(f"{name}={state}" for name, state in failed.items()))
                else:
                    checks[label] = "PASS_REVIEWED" if "PASS_REVIEWED" in states.values() else "PASS"
        # Bind the actual qualification policy as well as native stage provenance.
        if not issues:
            for path in (Path(__file__), Path(__file__).with_name("qualify.py")):
                self.add(path.resolve())
        return checks, issues, files, external
