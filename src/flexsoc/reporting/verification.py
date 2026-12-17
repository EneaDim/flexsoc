"""Read verification summaries while retaining the existing detailed explorers."""
from pathlib import Path

from flexsoc.reporting.core import report, table


def model_review(workspace: Path) -> dict:
    """Use the public Model Tests reader, never execute a model or write Evidence."""
    from flexsoc.api.dv.model.api import ModelDVAPI, ModelTestsRequest

    result = ModelDVAPI().execute(ModelTestsRequest(action="show", run_dir=workspace))
    data = {"status": result.status, "freshness": result.freshness, "integrity": result.integrity,
            "acceptance_freshness": result.acceptance_freshness,
            "acceptance_integrity": result.acceptance_integrity, "cases": result.cases,
            "runners": result.runners, "reasons": result.case_reasons, "changes": result.changes,
            "detail": result.detail, "summary": str(result.summary)}
    rows = [{"case": name, "status": status, "reason": result.case_reasons.get(name)}
            for name, status in result.cases.items()]
    return report("model", "Model verification", data, [table("Cases", rows),
                  table("Runners", [{"runner": name, "exit_code": value}
                                    for name, value in result.runners.items()])],
                  limitations=("Numerical plots and source review: use fx mtest --report explicitly.",))


def functional_review(workspace: Path, interface: str) -> dict:
    """Read the RTL test matrix without running simulation or generating vectors."""
    from flexsoc.api.dv.rtl.functional.api import RTLTestsAPI, RTLTestsRequest

    data = RTLTestsAPI().execute(RTLTestsRequest(action="show", run_dir=workspace,
                                                interface=interface)).as_dict()
    return report("functional", "RTL functional verification", data,
                  [table("Interface summary", data["summary"]),
                   table("Scenarios", data["scenario_matrix"])],
                  context={"interface": interface}, limitations=(
                      "Aggregate freshness and integrity refer to authored functional inputs; individual scenario states remain in the matrix.",
                      "For waveform, numerical streams and CSR explorers, use fx rtest --report explicitly."))


def vector_review(workspace: Path, project: Path, interface: str) -> dict:
    """Compare portable vectors with independently recorded consumer evidence.

    This is a read-only comparison, not an equivalence or qualification gate.
    A same-named passing Scenario is not a replay unless its execution sealed
    the exact current Model Test closure and used the same seed.
    """
    import re
    from flexsoc.api.dv.rtl.functional.api import RTLTestsAPI, RTLTestsRequest
    from flexsoc.tasks.core.evidence.store import EvidenceStore
    from flexsoc.tasks.dv.rtl.functional.scenario import load_verified_vectors
    from flexsoc.tasks.signoff.signoff import SignoffRequest, SignoffTask

    store = EvidenceStore(workspace)
    workspace = store.run_dir
    model = store.inspect_one("dv/model")
    rows = []

    def consumer(stage, data_reader, inventory, seed):
        entry = store.inspect_one(stage)
        if entry.state == "MISSING" and entry.integrity == "MISSING":
            return "NOT_RUN"
        if entry.integrity != "VERIFIED" or entry.state != "RECORDED":
            return f"UNVERIFIED ({entry.integrity})"
        if entry.freshness != "CLEAN":
            return entry.freshness
        try:
            status, freshness, integrity, actual_seed = data_reader()
        except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
            return f"UNAVAILABLE ({exc})"
        if integrity != "VERIFIED" or freshness != "CLEAN":
            return f"{status} / {freshness} / {integrity}"
        # Never turn a failed native execution into a replay PASS.
        if status != "PASS":
            return status
        if actual_seed != seed or any(entry.inputs.get(name) != digest for name, digest in inventory.items()):
            return "PASS (not bound to this vector)"
        return "PASS (verified replay)"

    def rtl_result(case):
        result = RTLTestsAPI().execute(RTLTestsRequest(action="show", run_dir=workspace,
                                                        interface=interface, test=case))
        return result.status, result.freshness, result.integrity, result.metrics.get("seed")

    def gate_result(case, abstraction):
        reader = SignoffTask(SignoffRequest(action="show", run_dir=workspace,
                             project_root=project, interface=interface, stage=abstraction, test=case))
        result = reader.inspect_stage(f"signoff/{abstraction}/{interface}/gls/{case}")
        return result.status, result.freshness, result.integrity, result.details.get("seed")

    pattern = r"dv/model/results/python/vectors/([A-Za-z][A-Za-z0-9_]*)-(\d+)\.json"
    for key in sorted(model.outputs):
        match = re.fullmatch(pattern, key)
        if not match:
            continue
        case, seed = match[1], int(match[2])
        row = {"case": case, "seed": seed, "vector": key, "sha256": model.outputs[key],
               "model": "UNAVAILABLE", "rtl": "—", "gls_syn": "—", "gls_impl": "—"}
        try:
            vector = load_verified_vectors(workspace, case, seed)
            inventory = store.fingerprint({p.relative_to(workspace).as_posix(): p for p in vector.dependencies})
            row["model"] = "PASS (verified export)"
            row["rtl"] = consumer(f"dv/rtl/functional/execution/{interface}/{case}",
                                  lambda: rtl_result(case), inventory, seed)
            for abstraction, column in (("post_syn", "gls_syn"), ("post_impl", "gls_impl")):
                row[column] = consumer(f"signoff/{abstraction}/{interface}/gls/{case}/execution",
                                       lambda: gate_result(case, abstraction), inventory, seed)
        except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
            row["model"] = f"UNAVAILABLE ({exc})"
        rows.append(row)
    return report("vectors", "Cross-abstraction verification", {"model_freshness": model.freshness,
                  "model_integrity": model.integrity}, [table("Recorded portable Python vectors", rows,
                    ("case", "seed", "model", "rtl", "gls_syn", "gls_impl", "sha256", "vector"))],
                  context={"interface": interface}, limitations=(
                      "Only recorded portable Python vectors are listed; an empty table establishes no replay.",
                      "PASS (verified replay) requires the same seed, current passing consumer evidence and exact Model closure.",
                      "Different PPA workspaces remain independent; transfer the sealed Model closure explicitly.",
                      "This matrix does not prove equivalence, timing, power accuracy or qualification."))
