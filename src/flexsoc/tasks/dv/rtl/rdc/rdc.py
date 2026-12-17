"""Independent RDC lifecycle over recorded Graph artifacts."""
from dataclasses import dataclass, fields
from pathlib import Path
import json
from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.dv.rtl.crossing.structural import load_design
from flexsoc.tasks.design.rtl.graph.clock_reset import clockless_ast_issue, clockless_structure_issue
from flexsoc.tasks.design.rtl.graph.ast import read_ast
from flexsoc.tasks.dv.rtl.crossing.records import CrossingRecord
from flexsoc.tasks.dv.rtl.crossing.sdc import attach_sdc_result, bind_clock_intent, resolve_sdc
from flexsoc.tasks.dv.rtl.crossing.review import update_reviews
from .checks import RULES, run_checks


@dataclass(frozen=True)
class RdcRequest:
    """Select an explicit operation and persisted RTL interface."""
    action: str = "summary"
    run_dir: Path | None = None
    interface: str = "reg_iface"
    project_root: Path | None = None
    selector: str | None = None
    message: str = ""
    reviewer: str = ""
    reference: str = ""
    sdc: Path | None = None


@dataclass(frozen=True)
class RdcResult:
    """Return the recorded result and independent Evidence dimensions."""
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
        """Expose the typed result as JSON-compatible data."""
        data = {field.name: getattr(self, field.name) for field in fields(self)}
        for name in ("summary", "report"):
            if data[name] is not None:
                data[name] = str(data[name])
        return data


class RdcTask(InternalTask[RdcResult]):
    """Own the RDC analysis without executing another stage."""

    def __init__(self, request: RdcRequest):
        """Retain explicit intent without performing I/O."""
        self.request = request

    def run(self) -> RdcResult:
        """Dispatch production or read-only inspection."""
        action = self.request.action
        if self.request.sdc is not None and action != "run":
            raise ValueError("SDC input requires the run action")
        if action == "run":
            return self.execute_analysis()
        if action == "docs":
            return self.docs()
        if action not in {"validate", "summary", "show", "debug", "accept", "revoke"}:
            raise ValueError("unsupported RDC action")
        record = CrossingRecord(self.request, "rdc")
        graph = record.graph
        if action in {"accept", "revoke"}:
            def inspect():
                """Read the technical snapshot and independent review ledger."""
                return record.inspect()
            return RdcResult(**update_reviews(self.request, graph, f"dv/rtl/rdc/{self.request.interface}", inspect))
        result = record.inspect()
        if (action == "validate" and result["freshness"] == "CLEAN"
                and result["integrity"] == "VERIFIED" and result["technical_status"] != "NOT_RUN"):
            EvidenceStore(graph.run_dir).revalidate_record(f"dv/rtl/rdc/{self.request.interface}")
        if action == "debug":
            self.debug(result)
        return RdcResult(**result)

    def docs(self) -> RdcResult:
        """Return the supported rule catalog without accessing a workspace."""
        selector = self.request.selector
        if selector and selector not in RULES:
            raise ValueError(f"unknown RDC rule: {selector}")
        rules = [{"id": key, **value} for key, value in RULES.items() if not selector or key == selector]
        return RdcResult("docs", "rdc", self.request.interface, "", "NOT_RUN", "N/A", "N/A", "N/A",
                         "DOCUMENTED", None, None, {"rules": rules}, {})

    def debug(self, result: dict) -> None:
        """Validate the requested recorded identifier without changing the report."""
        selector = self.request.selector
        checks = result["details"].get("checks", ())
        known = {check["id"] for check in checks}
        for check in checks:
            for index, item in enumerate(check["findings"], 1):
                known.add(item.get("finding_id", f"{check['id']}-F{index:03d}"))
                if item.get("crossing_id"):
                    known.add(item["crossing_id"])
        known.update(t["key"] for t in result["review"].get("targets", ()))
        known.update(t["id"] for t in result["review"].get("targets", ()))
        known.update(f"{t['dimension']}:{t['finding_id']}" for t in result["review"].get("targets", ()))
        if selector not in known:
            raise ValueError(f"unknown recorded RDC identifier: {selector}; use --show or --docs")

    def execute_analysis(self) -> RdcResult:
        """Consume clean Graph artifacts and record the supported checks."""
        record = CrossingRecord(self.request, "rdc")
        graph = record.graph
        state = graph.inspect()
        if state.status != "CLEAN":
            raise ValueError(f"Graph is {state.status}; run fx graph --run --itf {self.request.interface}")
        selected_sdc = (record.sdc_path(self.request.sdc)
                        if self.request.sdc is not None else None)
        inputs = record.inputs(selected_sdc)
        snapshot = EvidenceStore(graph.run_dir).fingerprint(inputs)
        config = json.loads(graph.flist.settings.read_text(encoding="utf-8"))
        ast = read_ast(state.ast)
        constraints = (resolve_sdc(selected_sdc.read_text(encoding="utf-8"), ast, graph.top)
                       if selected_sdc is not None else None)
        clockless = graph.interface == "direct" and config.get("clock_domains") == []
        issue = clockless_ast_issue(ast, state) if clockless else ""
        design = load_design(ast, graph.top, config, consume_ast=True,
                             clockless_candidate=clockless and not issue)
        del ast
        if clockless:
            issue = issue or clockless_structure_issue(design)
            if issue:
                design.limitations.add(issue)
        sdc_details = None
        if constraints is not None:
            config, sdc_details = bind_clock_intent(constraints, design, config)
            sdc_details["path"] = selected_sdc.relative_to(graph.run_dir).as_posix()
        data = run_checks(design, config, state.ports, clockless=clockless and not issue)
        if sdc_details is not None:
            attach_sdc_result(data, sdc_details, design)
        data.update(schema="flexsoc.rdc.slang.v12", top=graph.top,
                    interface=self.request.interface, sequential_elements=len(design.registers),
                    scope="rdc", analysis="Slang AST: supported static composite paths and conservative fallback")
        del design
        record.publish(data, snapshot)
        del data
        return RdcResult(**record.inspect())
