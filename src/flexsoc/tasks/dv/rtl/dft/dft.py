"""Independent RTL DFT lifecycle over the persisted Slang Graph."""

from dataclasses import dataclass, fields
import json
from pathlib import Path

from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.design.rtl.graph.ast import read_ast
from flexsoc.tasks.dv.rtl.crossing.records import CrossingRecord
from flexsoc.tasks.dv.rtl.crossing.review import update_reviews
from flexsoc.tasks.dv.rtl.crossing.sdc import bind_clock_intent, resolve_sdc
from flexsoc.tasks.dv.rtl.crossing.structural import load_design
from flexsoc.tasks.design.rtl.graph.clock_reset import clockless_ast_issue, clockless_structure_issue
from .checks import RULES, run_checks


@dataclass(frozen=True)
class DftRequest:
    """Select one explicit screening or inspection operation."""

    action: str = "summary"
    run_dir: Path | None = None
    interface: str = "reg_iface"
    project_root: Path | None = None
    sdc: Path | None = None
    selector: str | None = None
    message: str = ""
    reviewer: str = ""
    reference: str = ""


@dataclass(frozen=True)
class DftResult:
    """Keep structural assessment and recorded Evidence independent."""

    action: str
    scope: str
    interface: str
    top: str
    technical_status: str
    freshness: str
    integrity: str
    upstream: str
    status: str
    summary: Path | None
    report: Path | None
    details: dict
    review: dict

    def as_dict(self) -> dict:
        """Serialize report paths without changing the technical result."""
        data = {field.name: getattr(self, field.name) for field in fields(self)}
        for name in ("summary", "report"):
            if data[name] is not None:
                data[name] = str(data[name])
        return data


class DftTask(InternalTask[DftResult]):
    """Screen pre-scan testability without executing CDC, RDC or synthesis."""

    def __init__(self, request: DftRequest):
        """Retain the request without performing I/O."""
        self.request = request

    def run(self) -> DftResult:
        """Dispatch the requested operation only."""
        request = self.request
        if request.sdc is not None and request.action != "run":
            raise ValueError("SDC input requires the run action")
        if request.action == "docs":
            return DftResult("docs", "dft", request.interface, "", "NOT_RUN", "N/A", "N/A",
                             "N/A", "DOCUMENTED", None, None,
                             {"rules": [{"id": key, **rule} for key, rule in RULES.items()]}, {})
        if request.action not in {"run", "validate", "summary", "show", "debug", "accept", "revoke"}:
            raise ValueError("unsupported DFT action")
        record = CrossingRecord(request, "dft")
        if request.action == "run":
            return self.execute_analysis(record)
        if request.action in {"accept", "revoke"}:
            return DftResult(**update_reviews(request, record.graph,
                             f"dv/rtl/dft/{request.interface}", record.inspect))
        result = record.inspect()
        if request.action == "debug":
            known = {check["id"] for check in result["details"].get("checks", ())}
            known.update(item["finding_id"] for check in result["details"].get("checks", ())
                         for item in check["findings"])
            known.update(target["key"] for target in result["review"].get("targets", ()))
            if request.selector not in known:
                raise ValueError(f"unknown recorded DFT identifier: {request.selector}; use --show")
        if (request.action == "validate" and result["freshness"] == "CLEAN"
                and result["integrity"] == "VERIFIED" and result["technical_status"] != "NOT_RUN"):
            EvidenceStore(record.graph.run_dir).revalidate_record(f"dv/rtl/dft/{request.interface}")
        return DftResult(**result)

    def execute_analysis(self, record: CrossingRecord) -> DftResult:
        """Consume only current Graph and explicit SDC, then publish the screening."""
        graph = record.graph
        state = graph.inspect()
        if state.status != "CLEAN" or state.integrity != "VERIFIED":
            raise ValueError(f"Graph is {state.status}; run fx graph --run --itf {graph.interface}")
        selected = record.sdc_path(self.request.sdc) if self.request.sdc is not None else None
        inputs = record.inputs(selected)
        snapshot = EvidenceStore(graph.run_dir).fingerprint(inputs)
        config = json.loads(graph.flist.settings.read_text(encoding="utf-8"))
        ast = read_ast(state.ast)
        constraints = resolve_sdc(selected.read_text(encoding="utf-8"), ast, graph.top) if selected else None
        clockless = graph.interface == "direct" and config.get("clock_domains") == []
        issue = clockless_ast_issue(ast, state) if clockless else ""
        design = load_design(ast, graph.top, config, consume_ast=True,
                             clockless_candidate=clockless and not issue)
        del ast
        if clockless:
            issue = issue or clockless_structure_issue(design)
            if issue:
                design.limitations.add(issue)
        details = None
        if constraints is not None:
            _, details = bind_clock_intent(constraints, design, config)
            details["path"] = selected.relative_to(graph.run_dir).as_posix()
        data = run_checks(design, details)
        if details is not None:
            data["sdc"] = details
        data.update(schema="flexsoc.dft.slang.v3", scope="dft", top=graph.top,
                    interface=graph.interface, sequential_elements=len(design.registers),
                    analysis="PRE_SCAN_SHIFT_SCREENING")
        del design
        record.publish(data, snapshot)
        return DftResult(**record.inspect())
