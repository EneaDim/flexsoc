"""Generate an editable SDC from a clean elaborated Graph and actual Config timing intent."""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.config.config import Configuration
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES
from flexsoc.tasks.design.rtl.graph.graph import Graph
from flexsoc.tasks.design.rtl.graph.clock_reset import reconcile_domains, require_clockless_graph
from flexsoc.templates.engine import templates


DEFAULTS = {"clock_period_ns": 10.0, "input_delay_ns": 1.0,
            "output_delay_ns": 1.0, "input_transition_ns": 0.1,
            "output_load": 0.1, "clock_uncertainty_ratio": 0.05}


@dataclass(frozen=True, slots=True)
class SdcRequest:
    """Identify exactly one selected interface and operation."""

    action: str = "summary"
    run_dir: Path | None = None
    interface: str = "reg_iface"
    force: bool = False
    project_root: Path | None = None


@dataclass(frozen=True, slots=True)
class SdcResult:
    """Keep generation, output acceptance and execution provenance independent."""

    action: str
    interface: str
    top: str
    status: str
    constraints: Path
    report: Path
    authored_freshness: str
    authored_integrity: str
    execution_freshness: str
    execution_integrity: str
    clocks: tuple[dict[str, object], ...] = ()
    issues: tuple[dict[str, str], ...] = ()
    checks: dict[str, object] = field(default_factory=dict)
    scope: str = "STRUCTURAL_SDC"

    @property
    def authored_evidence(self) -> str:
        """Summarize acceptance and integrity of the editable SDC."""
        from flexsoc.tasks.core.evidence.store import evidence_state
        return evidence_state(self.authored_freshness, self.authored_integrity)

    @property
    def execution_evidence(self) -> str:
        """Summarize recorded inputs and outputs without asserting timing signoff."""
        from flexsoc.tasks.core.evidence.store import evidence_state
        return evidence_state(self.execution_freshness, self.execution_integrity)

    def as_dict(self) -> dict[str, object]:
        """Serialize the existing Result without producing artifacts."""
        return {"action": self.action, "interface": self.interface, "top": self.top,
                "status": self.status, "scope": self.scope,
                "authored_evidence": self.authored_evidence,
                "execution_evidence": self.execution_evidence,
                "constraints": str(self.constraints), "report": str(self.report),
                "authored_freshness": self.authored_freshness,
                "authored_integrity": self.authored_integrity,
                "execution_freshness": self.execution_freshness,
                "execution_integrity": self.execution_integrity,
                "clocks": list(self.clocks), "issues": list(self.issues),
                "checks": self.checks}


class Sdc:
    """Read a recorded constraint set and its current Evidence."""

    def __init__(self, request: SdcRequest):
        """Select the run and SDC paths without modifying the workspace."""
        if request.interface not in RTL_INTERFACES:
            raise ValueError("unsupported SDC interface")
        self.request = request
        self.config = Configuration(request.run_dir)
        self.run_dir = self.config.run_dir
        self.interface = request.interface
        self.folder = self.run_dir / "design/rtl/interfaces" / self.interface / "sdc"
        self.constraints = self.folder / f"{self.config.read()['name']}.sdc"
        self.report = self.folder / "results/summary.json"
        self.authored_stage = f"design/rtl/sdc/{self.interface}"
        self.execution_stage = f"{self.authored_stage}/execution"

    def evidence(self, stage: str):
        """Inspect existing generic Evidence without writing acceptance records."""
        return EvidenceStore(self.run_dir).inspect_one(stage)

    def relative(self, path: Path) -> str:
        """Express a tracked artifact relative to its selected run."""
        return path.relative_to(self.run_dir).as_posix()

    def inspect(self, action: str) -> SdcResult:
        """Read saved results and Evidence without generating or repairing files."""
        authored = self.evidence(self.authored_stage)
        execution = self.evidence(self.execution_stage)
        status = "NOT_RUN"
        clocks: tuple[dict[str, object], ...] = ()
        issues: tuple[dict[str, str], ...] = ()
        checks: dict[str, object] = {}
        if self.report.is_symlink() or self.constraints.is_symlink():
            raise ValueError("unsafe SDC file")
        if self.report.is_file():
            document = json.loads(self.report.read_text(encoding="utf-8"))
            if (document.get("schema") != 2 or document.get("interface") != self.interface
                    or document.get("top") != self.config.read()["name"]):
                raise ValueError("invalid SDC result")
            status = document["status"]
            clocks, issues, checks = (tuple(document["clocks"]),
                                     tuple(document["issues"]), document["checks"])
        if action == "validate":
            status = "VALIDATED"
        freshness = execution.freshness
        if execution.state == "RECORDED" and execution.integrity == "VERIFIED":
            graph = Graph(self.run_dir, self.interface, self.request.project_root).inspect()
            if graph.status != "CLEAN" or graph.integrity != "VERIFIED":
                freshness = "STALE"
        return SdcResult(action, self.interface, self.config.read()["name"], status,
                         self.constraints, self.report, authored.freshness,
                         authored.integrity, freshness, execution.integrity,
                         clocks, issues, checks)


class SdcTask(InternalTask[SdcResult]):
    """Generate and accept constraints from the shared Graph and Config."""

    def __init__(self, request: SdcRequest):
        """Select the constraint domain without invoking any tool."""
        self.sdc = Sdc(request)

    def run(self) -> SdcResult:
        """Dispatch only this stage's requested action exactly once."""
        action = self.sdc.request.action
        if self.sdc.request.force and action != "run":
            raise ValueError("--force requires --run")
        if action == "run":
            config, graph = self.inputs()
            for path in (self.sdc.folder, self.sdc.constraints, self.sdc.report, self.sdc.report.parent):
                if path.is_symlink():
                    raise ValueError(f"unsafe SDC path: {path}")
            if self.sdc.constraints.exists() and not self.sdc.request.force:
                raise FileExistsError(f"SDC already exists; edit and --validate, or --run --force: {self.sdc.constraints}")
            paths = (self.sdc.config.path, graph.index)
            if self.sdc.interface == "direct" and config.get("clock_domains") == []:
                paths += (graph.ast,)
            sources = {self.sdc.relative(path): path for path in paths}
            evidence = EvidenceStore(self.sdc.run_dir)
            snapshot = evidence.fingerprint(sources)
            content, clocks, issues, checks = self.generate(config, graph)
            if evidence.fingerprint(sources) != snapshot:
                raise ValueError("Config or Graph changed during SDC generation")
            status = "PARTIAL" if issues else "GENERATED"
            document = {"schema": 2, "interface": self.sdc.interface, "top": graph.top,
                        "status": status, "scope": "STRUCTURAL_SDC", "clocks": clocks,
                        "issues": issues, "checks": checks}
            self.sdc.report.parent.mkdir(parents=True, exist_ok=True)
            self.publish(self.sdc.constraints, content)
            self.publish(self.sdc.report, json.dumps(document, indent=2, sort_keys=True) + "\n")
            outputs = {self.sdc.relative(path): path for path in (self.sdc.constraints, self.sdc.report)}
            EvidenceStore(self.sdc.run_dir).publish("record", self.sdc.execution_stage, sources, outputs)
            return self.sdc.inspect(action)
        if action == "validate":
            if self.sdc.constraints.is_symlink() or not self.sdc.constraints.is_file():
                raise FileNotFoundError(f"SDC missing: {self.sdc.constraints}")
            if not self.sdc.constraints.read_text(encoding="utf-8").strip():
                raise ValueError("SDC is empty")
            EvidenceStore(self.sdc.run_dir).publish("accept", self.sdc.authored_stage, {self.sdc.relative(self.sdc.constraints): self.sdc.constraints})
            return self.sdc.inspect(action)
        if action in {"summary", "show"}:
            return self.sdc.inspect(action)
        raise ValueError(f"unsupported SDC action: {action}")

    def inputs(self) -> tuple[dict[str, object], object]:
        """Read actual Config and clean Graph without starting other producers."""
        config = self.sdc.config.read()
        # Check the consumed timing intent; a separate Config acceptance is
        # a qualification concern, not a prerequisite for constraint generation.
        self.sdc.config.check(config)
        graph = Graph(self.sdc.run_dir, self.sdc.interface, self.sdc.request.project_root).inspect()
        if graph.status != "CLEAN" or graph.integrity != "VERIFIED":
            raise ValueError(f"Graph is {graph.status}; run fx graph --run --itf {self.sdc.interface}")
        if graph.top != config["name"]:
            raise ValueError("Graph top and configured IP do not match")
        return config, graph

    def generate(self, config: dict[str, object], graph: object):
        """Classify Graph ports, then render the editable SDC with the shared Jinja engine."""
        ports = graph.ports
        boundary = {str(port["name"]): str(port["direction"]) for port in ports}
        domains = list(config.get("clock_domains", []))
        configured = {domain["clock"] for domain in domains}
        for port in ports:
            if (port.get("direction") == "input" and
                    port.get("role") == "clock-candidate" and
                    port["name"] not in configured):
                # Preserve a real Graph clock even without authored clock intent.
                domains.append({"name": port["name"], "clock": port["name"]})
        defaults = {**DEFAULTS, **config.get("sdc_defaults", {})}
        clocks: list[dict[str, object]] = []
        clock_rows: list[dict[str, str]] = []
        issues: list[dict[str, str]] = []
        # Preserve SDC's documented provisional constraints, but report all
        # Config/Graph mismatches through the same verifier used by Cocotb.
        for issue in reconcile_domains(list(config.get("clock_domains", [])), ports, graph.events):
            issues.append({"severity": "WARNING" if issue.code == "AMBIGUOUS_EDGE" else "ERROR",
                           "code": issue.code, "message": str(issue)})
        virtual = None
        if self.sdc.interface == "direct" and config.get("clock_domains") == []:
            authored = config.get("sdc_defaults", {})
            try:
                require_clockless_graph(graph, config)
                if not {"clock_period_ns", "input_delay_ns", "output_delay_ns"} <= authored.keys():
                    raise ValueError("author clock_period_ns, input_delay_ns and output_delay_ns for the virtual timing reference")
                if authored["input_delay_ns"] + authored["output_delay_ns"] >= authored["clock_period_ns"]:
                    raise ValueError("virtual timing budget must leave a positive input-to-output delay")
                virtual = {"name": "virtual_io", "period_text": f"{authored['clock_period_ns']:g}"}
            except ValueError as exc:
                issues.append({"severity": "ERROR", "code": "CLOCKLESS_INTENT", "message": str(exc)})
        reset_notes: list[str] = []
        control_notes: list[str] = []
        reset_seen: set[str] = set()
        inouts: list[str] = []
        inputs: list[dict[str, str]] = []
        outputs: list[dict[str, str]] = []
        unresolved_notes: list[str] = []
        relationships: list[dict[str, str]] = []
        domain_by_clock = {str(domain["clock"]): domain for domain in domains}
        controls = set(domain_by_clock)
        for domain in domains:
            if domain.get("reset"):
                controls.add(domain["reset"])
        for port in ports:
            if port.get("role") in {"clock-candidate", "reset-candidate", "edge-ambiguous"}:
                controls.add(str(port["name"]))

        # Select real primary clocks and document the configured reset intent.
        for domain in domains:
            clock = str(domain["clock"])
            if clock not in configured:
                issues.append({"severity": "WARNING", "code": "INFERRED_CLOCK_DEFAULT",
                               "message": f"{clock}: detected by Graph; period is a Config default"})
            if boundary.get(clock) != "input":
                issues.append({"severity": "WARNING", "code": "INVALID_CLOCK_PORT",
                               "message": f"configured clock {clock} is not a top input"})
                unresolved_notes.append(f"Configured clock {clock} is not an elaborated input")
                continue
            period = domain.get("period_ns", defaults["clock_period_ns"])
            clocks.append({"name": domain["name"], "port": clock, "period_ns": period,
                           "reset": domain.get("reset"), "reset_polarity": domain.get("reset_polarity")})
            clock_rows.append({"name": str(domain["name"]), "port": clock,
                               "period_text": f"{period:g}",
                               "period_origin": "Config" if "period_ns" in domain else "default"})
            reset = domain.get("reset")
            if reset and boundary.get(reset) != "input":
                issues.append({"severity": "WARNING", "code": "INVALID_RESET_PORT",
                               "message": f"configured reset {reset} is not a top input"})
                unresolved_notes.append(f"Configured reset {reset} is not a top input")
            elif reset and reset not in reset_seen:
                reset_notes.append(f"{reset}: {domain.get('reset_polarity', 'unspecified')}, domain {domain['name']}; EXEMPT from data I/O delay")
                reset_seen.add(reset)

        # Unknown relationships remain timed pending explicit engineering review.
        uncertainty_ratio = defaults["clock_uncertainty_ratio"]
        for clock in clock_rows:
            clock["uncertainty_text"] = f"{float(clock['period_text']) * uncertainty_ratio:g}"
            clock["uncertainty_percent"] = f"{uncertainty_ratio * 100:g}"

        # Apply only explicit clock relationships.
        live_clocks = {clock["port"] for clock in clocks}
        specified: set[frozenset[str]] = set()
        for relation in config.get("clock_relationships", []):
            first, second = relation["clocks"]
            pair = frozenset((first, second))
            specified.add(pair)
            if first not in live_clocks or second not in live_clocks:
                issues.append({"severity": "WARNING", "code": "UNRESOLVED_CLOCK_RELATIONSHIP",
                               "message": f"{first}/{second}: relationship references missing top clock"})
                unresolved_notes.append(f"Clock relationship {first} / {second} references a missing clock")
            elif relation["relation"] == "asynchronous":
                relationships.append({"first": first, "second": second, "kind": "asynchronous", "origin": "Config"})
            else:
                relationships.append({"first": first, "second": second, "kind": "synchronous", "origin": "Config"})
        ordered_clocks = [clock["port"] for clock in clocks]
        for index, first in enumerate(ordered_clocks):
            for second in ordered_clocks[index + 1:]:
                if frozenset((first, second)) not in specified:
                    issues.append({"severity": "WARNING", "code": "UNKNOWN_CLOCK_RELATIONSHIP",
                                   "message": f"{first}/{second}: declare timing relationship; paths remain timed"})
                    unresolved_notes.append(f"Clock relationship {first} / {second} is unknown; no exception applied")

        # One proven source from Graph is necessary for data I/O constraints.
        mapped = exempt = unresolved = 0
        for port in ports:
            name, direction = str(port["name"]), str(port["direction"])
            role = str(port.get("role", "data"))
            if name in controls or role in {"forwarded-clock", "inverted-clock"}:
                exempt += 1
                if name not in live_clocks and name not in reset_seen:
                    control_notes.append(f"{name}: {role}; EXEMPT from data I/O delay")
                if role in {"forwarded-clock", "inverted-clock"}:
                    issues.append({"severity": "WARNING", "code": "FORWARDED_CLOCK",
                                   "message": f"{name}: forwarded clock requires output timing review"})
                continue
            source = port.get("io_clock_sources", [])
            proven = (virtual is not None or (port.get("io_clock_complete") is True and isinstance(source, list)
                      and len(source) == 1 and source[0] in live_clocks))
            if not proven or direction not in {"input", "output"}:
                unresolved += 1
                issues.append({"severity": "WARNING", "code": "UNRESOLVED_IO",
                               "message": f"{name} ({direction}): no unique proven configured clock domain; sources={source}"})
                unresolved_notes.append(f"{direction} {name}: unresolved timing reference (Graph: {source})")
                if direction == "inout":
                    inouts.append(name)
                if direction in {"input", "output"}:  # Keep each real top port in its own section.
                    (inputs if direction == "input" else outputs).append(
                        {"name": name, "status": "UNTIMED", "sources": ", ".join(source) if isinstance(source, list) else "unknown"})
                continue
            clock = virtual["name"] if virtual else source[0]
            detail = {"name": name, "status": "TIMED", "clock": clock,
                      "delay": f"{(defaults['input_delay_ns'] if direction == 'input' else defaults['output_delay_ns']):g}",
                      "electrical": f"{(defaults['input_transition_ns'] if direction == 'input' else defaults['output_load']):g}"}
            (inputs if direction == "input" else outputs).append(detail)
            mapped += 1
        if not clocks and virtual is None:
            issues.append({"severity": "WARNING", "code": "CLOCK_UNRESOLVED",
                           "message": "Graph proves no configured or structural primary clock"})
        checks = {"top_ports": len(ports), "mapped_data_ports": mapped,
                  "exempt_control_ports": exempt, "unresolved_ports": unresolved,
                  "coverage": "PARTIAL" if issues else "COMPLETE"}
        content = templates.render(
            "design/rtl/sdc/constraints.sdc.j2", top=graph.top, interface=self.sdc.interface,
            clocks=clock_rows, virtual=virtual, relationships=relationships, reset_notes=reset_notes,
            top_port_count=len(ports), inouts=inouts,
            control_notes=control_notes, inputs=inputs, outputs=outputs,
            unresolved_notes=unresolved_notes)
        if virtual:
            clocks.append({"name": virtual["name"], "port": None,
                           "period_ns": float(virtual["period_text"]), "kind": "virtual"})
        return content, clocks, issues, checks

    def publish(self, path: Path, content: str) -> None:
        """Atomically publish one stage artifact, rejecting symlink destinations."""
        if path.is_symlink() or path.parent.is_symlink():
            raise ValueError(f"unsafe SDC destination: {path}")
        temporary = None
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                             prefix=".sdc-", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(content)
            os.replace(temporary, path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
