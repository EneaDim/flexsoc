"""Assemble an offline IP review from independent public stage snapshots."""
from collections.abc import Callable
from pathlib import Path
import re

from flexsoc.reporting.core import report, table, tree, write_report


STAGES = ("model", "graph", "sdc", "lint", "cdc", "rdc", "functional", "formal", "syn", "sta", "power_estimate")


def qualification_review(workspace: Path, interface: str, tests: tuple[str, ...]) -> dict:
    """Inspect explicit existing attestations rather than evaluating new gates."""
    from flexsoc.api.core.qualify.api import QualifyAPI, QualifyRequest

    rows = []
    scopes = [("L1", "all", None), ("L2", "all", None), ("L2", interface, None)]
    scopes.extend((level, interface, test) for level in ("L3", "L4") for test in tests)
    for level, scope, workload in scopes:
        result = QualifyAPI().execute(QualifyRequest(action="show", run_dir=workspace,
                                                    level=level, interface=scope, test=workload or "smoke"))
        rows.append({"level": level, "scope": scope, "workload": workload, "status": result.status,
                     "checks": result.checks, "issues": list(result.issues), "report": str(result.report)})
    return report("qualification", "Recorded qualification attestations", {}, [
        table("Existing decisions", rows)], limitations=("No qualification run is performed by this dashboard.",
        "L3/L4 are scoped to mapped/routed netlists and selected workloads; no L2 or L5 claim is implied."))


def dashboard(output: Path, workspace: Path, project: Path, interface: str, abstraction: str,
              tests: tuple[str, ...], exploration: Path | None, collect: Callable[..., dict]) -> int:
    """Write a linked review bundle, recording unavailable readers without hiding errors."""
    if not tests or len(set(tests)) != len(tests) or any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", t) for t in tests):
        raise ValueError("dashboard requires distinct safe Scenario names")
    requests = [(stage, "", stage) for stage in STAGES]
    requests.extend((stage, test, f"{stage}/{test}") for stage in ("power_analysis", "fusion") for test in tests)
    if exploration is not None:
        requests.append(("ppa", "", "ppa"))
    requests.append(("qualification", "", "qualification"))
    requests.append(("vectors", "", "vectors"))
    entries, documents, errors = [], [], []
    for stage, test, target in requests:
        try:
            if stage == "qualification":
                document = qualification_review(workspace, interface, tests)
            elif stage == "vectors":
                from flexsoc.reporting.verification import vector_review
                document = vector_review(workspace, project, interface)
            else:
                document = collect(stage, workspace, project, interface, abstraction, test or "smoke", exploration)
        except (OSError, ValueError, RuntimeError, KeyError) as exc:
            errors.append({"stage": target, "reason": str(exc)})
            document = report(stage, f"{target}: unavailable", {"status": "UNAVAILABLE"},
                              [tree("Reader error", str(exc))])
        entries.append({"stage": stage, "workload": test or None, "title": document["title"],
                        "path": f"{target}/index.html", **document["states"]})
        documents.append((target, document))
    limitations = ["Independent stage snapshots; no native tools, acceptance or qualification runs are triggered.",
                   "No aggregate PASS or qualification is inferred. Only explicit existing attestations are displayed.",
                   "Model and functional views are summaries; their detailed native explorers remain available separately."]
    if exploration is None:
        limitations.append("No PPA snapshot selected; provide --exploration to include a saved run.")
    root = report("dashboard", "IP engineering review", {"read_errors": errors}, [
        {"kind": "links", "title": "Stage reports", "entries": entries},
        table("Recorded stage states", entries), tree("Reader diagnostics", errors)],
        context={"workspace": str(workspace), "interface": interface, "abstraction": abstraction,
                 "workloads": list(tests)}, limitations=tuple(limitations))
    write_report(output, root)
    for target, document in documents:
        write_report(output / target, document)
    return int(bool(errors))
