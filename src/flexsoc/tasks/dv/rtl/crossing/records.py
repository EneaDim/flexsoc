"""Read and publish the selected crossing report and its sealed Evidence."""
import hashlib
import json
from pathlib import Path
from flexsoc.tasks.design.rtl.graph.graph import Graph
from flexsoc.tasks.core.evidence.store import EvidenceStore
from .encoding import unpack_document, write_document


def decode_summary(raw: bytes) -> dict:
    """Share repeated, read-only source coordinates while decoding a sealed report."""
    locations = {}
    fields = ("signal", "role", "file", "line", "end_line", "column", "end_column")
    keys = set(fields)

    def intern_location(value):
        """Keep the JSON values unchanged; pool only well-formed source locations."""
        if (value.keys() == keys
                and all(type(value[name]) is str for name in fields[:3])
                and type(value["line"]) is int
                and all(value[name] is None or type(value[name]) is int for name in fields[4:])):
            key = tuple(value[name] for name in fields)
            return locations.setdefault(key, value)
        return value

    return unpack_document(json.loads(raw, object_hook=intern_location))


class CrossingRecord:
    """Bind one CDC/RDC/DFT record to its actual structural inputs."""

    def __init__(self, request, scope: str):
        """Select an existing Graph without elaborating any RTL."""
        self.request, self.scope = request, scope
        self.graph = Graph(request.run_dir, request.interface, request.project_root)

    def sdc_path(self, selected: Path | str) -> Path:
        """Resolve an explicit run-local SDC path without copying or accepting files."""
        path = Path(selected)
        if path.is_absolute():
            try:
                path = path.relative_to(self.graph.run_dir)
            except ValueError as exc:
                raise ValueError("SDC must be inside the selected workspace; copy it explicitly") from exc
        if path.suffix != ".sdc":
            raise ValueError("SDC input must be a .sdc file")
        path = EvidenceStore(self.graph.run_dir).checked_file(path.as_posix())
        if not path.is_file():
            raise ValueError(f"missing SDC input: {path}")
        return path

    def inputs(self, selected_sdc: Path | str | None = None) -> dict:
        """Return the Graph input closure and explicitly selected SDC, if any."""
        graph = self.graph
        paths = [graph.ast, graph.index, graph.flist.settings, graph.flist.path, graph.flist.manifest]
        if selected_sdc is not None:
            from flexsoc.tasks.design.rtl.sdc.sdc import Sdc, SdcRequest

            path = self.sdc_path(selected_sdc)
            generated = Sdc(SdcRequest("summary", graph.run_dir, graph.interface,
                                       project_root=self.request.project_root))
            if path == generated.constraints:
                # Explicitly selected generated constraints must have been accepted
                # by the SDC stage. Never accept or generate them during CDC/RDC.
                store = EvidenceStore(graph.run_dir)
                accepted = store.inspect_one(generated.authored_stage)
                if ((accepted.state, accepted.freshness, accepted.integrity)
                        != ("ACCEPTED", "CLEAN", "VERIFIED")
                        or set(accepted.inputs) != {generated.relative(path)}):
                    raise ValueError(f"SDC is not current and accepted; run fx sdc --validate "
                                     f"--itf {graph.interface}")
                paths.extend((accepted.record, accepted.record.with_suffix(".sha256")))
            paths.append(path)
        return {path.relative_to(graph.run_dir).as_posix(): path for path in paths}

    def inspect(self) -> dict:
        """Read only recorded results, comparing live upstream freshness as well."""
        request, graph, scope = self.request, self.graph, self.scope
        run = graph.run_dir
        folder = run / "dv/rtl" / scope / request.interface
        summary = folder / "summary.json"
        report = folder / f"{scope}.rpt"
        entry = EvidenceStore(run).inspect_one(f"dv/rtl/{scope}/{request.interface}")
        data = {}
        summary_digest = None
        if (summary.is_file() and entry.integrity == "VERIFIED"
                and summary.relative_to(run).as_posix() in entry.outputs
                and summary.relative_to(run).as_posix() not in entry.changes
                and not any(p.is_symlink() for p in (summary, *summary.parents) if p == run or run in p.parents)):
            raw = summary.read_bytes()
            summary_digest = hashlib.sha256(raw).hexdigest()
            if summary_digest != entry.outputs[summary.relative_to(run).as_posix()]:
                raise ValueError("technical result changed during inspection")
            data = decode_summary(raw)
            del raw
        try:
            upstream = graph.inspect().status
        except (OSError, ValueError, KeyError) as exc:
            upstream = f"UNAVAILABLE: {exc}"
        schema_version = {"cdc": "v13", "rdc": "v12", "dft": "v3"}[scope]
        old_schema = bool(data) and data.get("schema") != f"flexsoc.{scope}.slang.{schema_version}"
        try:
            selected_sdc = data.get("sdc", {}).get("path")
            changed_inputs = (entry.state == "RECORDED"
                              and set(self.inputs(selected_sdc)) != set(entry.inputs))
        except (OSError, ValueError, TypeError, AttributeError):
            changed_inputs = True
        freshness = ("STALE" if old_schema or changed_inputs else entry.freshness if upstream == "CLEAN"
                     else "STALE" if entry.state == "RECORDED" else entry.freshness)
        result = {"action": request.action, "scope": scope, "interface": request.interface, "top": graph.top,
                "technical_status": data.get("technical_status", "NOT_RUN"), "freshness": freshness,
                "integrity": entry.integrity, "upstream": upstream,
                "status": ("CORRUPT" if entry.integrity == "CORRUPT" else "STALE" if freshness == "STALE"
                           else data.get("technical_status", "NOT_RUN")),
                "summary": summary if summary.is_file() else None,
                "report": report if report.is_file() else None, "details": data}
        from .review import inspect_reviews
        result["review"] = inspect_reviews(run, f"dv/rtl/{scope}/{request.interface}", result, summary_digest)
        return result

    def publish(self, data: dict, snapshot: dict) -> None:
        """Publish the independent check result using the existing Evidence writer."""
        request, graph, scope = self.request, self.graph, self.scope
        run = graph.run_dir
        folder = run / "dv/rtl" / scope / request.interface
        summary, report = folder / "summary.json", folder / f"{scope}.rpt"
        for path in (summary, report):
            if any(p.is_symlink() for p in (path, *path.parents) if p == run or run in p.parents):
                raise ValueError(f"unsafe report path: {path}")
        if graph.inspect().status != "CLEAN":
            raise ValueError("Graph changed during analysis; rerun explicitly")
        stage = f"dv/rtl/{scope}/{request.interface}"
        evidence = EvidenceStore(run)
        inputs = self.inputs(data.get("sdc", {}).get("path"))
        if evidence.fingerprint(inputs) != snapshot:
            raise ValueError("Analysis inputs changed during analysis; rerun explicitly")
        folder.mkdir(parents=True, exist_ok=True)
        write_document(summary, data)
        lines = [f"FlexSoC {scope.upper()} structural screening",
                 f"Top: {graph.top}", f"Interface: {request.interface}",
                 f"Technical status: {data['technical_status']}",
                 "Scope: observed structural subset, not behavioral or physical signoff.",
                 "Engineering review: inspect the current recorded closure with --show."]
        if "sdc" in data:
            lines.append(f"SDC input: {data['sdc']['path']} ({data['sdc']['scope']})")
            lines.append("SDC bindings and relationship decisions: summary.json")
        lines.append("Crossing assessment (structural subset): " + json.dumps(data.get("assessment_counts", {}), sort_keys=True))
        lines.append("Verification obligations (crossings): " + json.dumps(data.get("obligation_counts", {}), sort_keys=True))
        lines.append("Analysis coverage diagnostics: " + str(len(data.get("limitations", ()))))
        for check in data["checks"]:
            lines.append(f"{check['id']} {check.get('observation_status', check['status'])} (rule {check['status']}) [{check['coverage']}] ({check['finding_count']}) {check['name']}")
            for item in check["findings"]:
                identifier = item.get("finding_id", item.get("crossing_id", check["id"]))
                lines.append(f"  {identifier}: {item['status']} — {item['message']}")
        lines.append("Full technical findings and RTL traces: summary.json; inspect with --debug ID.")
        lines.extend(data["limitations"])
        evidence.write(report, ("\n".join(lines) + "\n").encode())
        EvidenceStore(run).publish("record", stage, inputs, {p.relative_to(run).as_posix(): p for p in (summary, report)})
