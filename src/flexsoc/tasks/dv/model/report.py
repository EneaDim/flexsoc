"""Produce a bounded, offline review of recorded numerical verification artifacts.

The producer never runs a model. The execution Evidence is authoritative; a
review snapshot has its own output record and cannot change the prior result.
"""
from __future__ import annotations

import csv
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import quote

from flexsoc.tasks.core.evidence.store import EvidenceEntry, EvidenceStore
from flexsoc.tasks.core.evidence.sources import spec_files
from flexsoc.templates.engine import templates

if TYPE_CHECKING:
    from .tests import ModelTestsResult

MAX_ROWS = 20_000
MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_TOTAL_BYTES = 64 * 1024 * 1024
MAX_SOURCE_BYTES = 64 * 1024


def numerical_dataset(folder: Path, sealed: set[Path], budget: int) -> tuple[dict, int]:
    """Read explicit plot metadata and a bounded CSV; reject ambiguous numerical data."""
    meta_path, csv_path = folder / "plots.json", folder / "vectors.csv"
    metrics_path = folder / "metrics.json"
    if not {meta_path, csv_path} <= sealed:
        raise ValueError("plot metadata or vectors not in verified execution outputs")
    if meta_path.stat().st_size > MAX_SOURCE_BYTES:
        raise ValueError("plot metadata exceeds preview limit")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if (meta.get("schema") != 1 or not isinstance(meta.get("plots"), list)
            or not isinstance(meta.get("case"), str) or type(meta.get("rows")) is not int):
        raise ValueError("invalid plot metadata schema")
    if csv_path.stat().st_size > min(MAX_FILE_BYTES, budget):
        raise ValueError("dataset exceeds embedded preview byte budget; open original CSV")
    with csv_path.open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream)
        fields = next(reader, [])
        if not fields or len(fields) != len(set(fields)) or len(fields) > 128:
            raise ValueError("invalid or duplicate vector columns")
        rows = []
        for row in reader:
            if len(rows) == MAX_ROWS:
                break
            if len(row) != len(fields):
                raise ValueError("CSV row does not match header")
            values = [float(value) for value in row]
            if not all(math.isfinite(value) for value in values):
                raise ValueError("non-finite numerical vectors")
            rows.append(values)
    if not rows or len(rows) != min(meta["rows"], MAX_ROWS):
        raise ValueError("recorded row count does not match plot metadata")
    for plot in meta["plots"]:
        if (plot["kind"] not in {"line", "scatter"} or plot["scale"] not in {"linear", "log"}
                or plot["x"] not in fields or not plot["series"]
                or any(series["column"] not in fields for series in plot["series"])):
            raise ValueError("plot references unknown fields or unsupported plot type")
        for name in ("title", "x_label", "y_label"):
            if not isinstance(plot[name], str):
                raise ValueError("invalid axis metadata")
        for limit in plot.get("limits", []):
            if not math.isfinite(float(limit["value"])):
                raise ValueError("invalid plot threshold")
        image = plot.get("image")
        if not isinstance(image, str) or Path(image).name != image or folder / image not in sealed:
            plot.pop("image", None)
    metrics = {}
    if metrics_path in sealed and metrics_path.stat().st_size <= MAX_SOURCE_BYTES:
        metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
        if not isinstance(metrics, dict):
            raise ValueError("metrics must be a JSON object")
    # Reject non-finite metadata or metrics before embedding in strict JSON.
    json.dumps([meta, metrics], allow_nan=False)
    return {"metadata": meta, "fields": fields, "rows": rows, "metrics": metrics,
            "truncated": len(rows) < meta["rows"]}, csv_path.stat().st_size


def write_model_report(result: ModelTestsResult, entry: EvidenceEntry, top: str,
                       pending: tuple[str, ...]) -> tuple[Path, dict]:
    """Render a snapshot from verified outputs plus clearly labeled current sources."""
    run = result.run_dir
    results = result.summary.parent
    destination = results.parent / "reports" / "index.html"
    for path in (destination, *destination.parents):
        if path == run:
            break
        if path.is_symlink():
            raise ValueError(f"unsafe Model Tests report destination: {path}")
    evidence = EvidenceStore(run)
    output_key = result.summary.relative_to(run).as_posix()
    valid_execution = (entry.integrity == "VERIFIED" and entry.state == "RECORDED"
                       and output_key in entry.outputs and not set(entry.changes) & set(entry.outputs)
                       and not result.detail)
    sealed = {run / key for key in entry.outputs if key.startswith("dv/model/results/")} if valid_execution else set()
    tracked = {}

    def link(path):
        """Produce a relative URL for a recorded or clearly labeled current file."""
        return quote(os.path.relpath(path, destination.parent), safe="/")

    def track(path):
        """Record only regular, run-local inputs of this derived review."""
        if path.is_file() and not any(p.is_symlink() for p in (path, *path.parents) if p != run):
            if path.resolve().is_relative_to(run):
                tracked[path.relative_to(run).as_posix()] = path
                return True
        return False

    for path in sealed:
        track(path)
    for path in (entry.record, entry.record.with_suffix(".sha256")):
        track(path)
    data = {"name": top, "snapshot": datetime.now(timezone.utc).isoformat(),
            "status": result.status if valid_execution else "NOT_VERIFIED" if result.summary.exists() else "NOT_RUN",
            "freshness": result.freshness, "integrity": result.integrity,
            "executed": valid_execution, "cases": result.cases if valid_execution else {
                name: "NOT_RUN" for name in pending},
            "reasons": result.case_reasons if valid_execution else {}, "runners": result.runners if valid_execution else {},
            "datasets": [], "sources": [], "artifacts": [], "changes": result.changes, "warnings": []}
    if not valid_execution:
        data["warnings"].append("No intact execution record; results are not presented as verified measurements.")
    elif result.freshness != "CLEAN":
        data["warnings"].append("Historical numerical results: current inputs differ from the recorded execution.")
    total = 0
    for path in sorted(sealed):
        data["artifacts"].append({"name": path.relative_to(run).as_posix(), "url": link(path), "bytes": path.stat().st_size})
        if path.name != "plots.json":
            continue
        try:
            dataset, consumed = numerical_dataset(path.parent, sealed, MAX_TOTAL_BYTES-total)
            total += consumed
            dataset["name"] = path.parent.relative_to(results).as_posix()
            dataset["csv"] = link(path.parent / "vectors.csv")
            dataset["meta"] = link(path)
            for plot in dataset["metadata"]["plots"]:
                if "image" in plot:
                    plot["image"] = link(path.parent / plot["image"])
            data["datasets"].append(dataset)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            data["warnings"].append(f"{path.parent.name}: {exc}")
    # Older result bundles may contain plain vectors or SVG but no plot metadata.
    # Keep their original links, never infer what the second column represents.
    try:
        documents = spec_files(run / "spec")
    except (OSError, ValueError) as exc:
        documents = ()
        data["warnings"].append(str(exc))
    for path in (*result.model_sources, *result.sources, *documents):
        if not track(path):
            continue
        key = path.relative_to(run).as_posix()
        if path.suffix not in {".py", ".c", ".h", ".m", ".md", ".yaml", ".json", ".txt"}:
            data["sources"].append({"name": key, "url": link(path), "text": "",
                                    "truncated": False, "matches_execution": valid_execution and key in entry.inputs and key not in entry.changes})
            continue
        with path.open(encoding="utf-8", errors="replace") as stream:
            content = stream.read(MAX_SOURCE_BYTES)
            truncated = bool(stream.read(1))
        data["sources"].append({"name": key, "url": link(path), "text": content, "truncated": truncated,
                                "matches_execution": valid_execution and key in entry.inputs and key not in entry.changes})
    # Embedded data must remain inert even when authored strings contain HTML.
    payload = json.dumps(data, ensure_ascii=True, allow_nan=False).replace("<", "\\u003c")
    document = templates.render("dv/model/report/index.html.j2", payload=payload)
    destination.parent.mkdir(parents=True, exist_ok=True)
    evidence.write(destination, document.encode("utf-8"))
    EvidenceStore(run).publish("record", "dv/reports/model", tracked, {destination.relative_to(run).as_posix(): destination})
    return destination, data
