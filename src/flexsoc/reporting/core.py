"""Common presentation primitives for offline engineering reports."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from flexsoc.templates.engine import templates


def embedded_json(value: object) -> str:
    """Encode strict inert JSON that cannot close an HTML script element."""
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True)
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def table(title: str, rows: list[dict], columns: tuple[str, ...] = (),
          *, note: str = "", chart: tuple[str, str] | None = None) -> dict:
    """Describe a sortable, searchable table with an optional numeric comparison."""
    return {"kind": "table", "title": title, "rows": rows, "columns": list(columns),
            "note": note, "chart": list(chart) if chart else None}


def tree(title: str, value: object, *, note: str = "") -> dict:
    """Describe a lazily expanded structured-data explorer."""
    return {"kind": "tree", "title": title, "value": value, "note": note}


def relations(title: str, edges: list[dict], *, note: str = "") -> dict:
    """Describe recorded source-to-target associations, not an inferred schematic."""
    return {"kind": "relations", "title": title, "edges": edges, "note": note}


def report(stage: str, title: str, result: dict, sections: list[dict],
           *, context: dict | None = None, limitations: tuple[str, ...] = ()) -> dict:
    """Build a snapshot without deriving new technical or qualification outcomes."""
    return {"schema": "flexsoc.review.v1", "stage": stage, "title": title,
            "snapshot": datetime.now(timezone.utc).isoformat(), "context": context or {},
            "states": {key: result[key] for key in (
                "status", "technical_status", "authored", "freshness", "integrity",
                "evidence_state", "accepted", "acceptance", "qualification", "upstream",
                "authored_freshness", "authored_integrity", "execution_freshness",
                "execution_integrity", "acceptance_freshness", "acceptance_integrity")
                if key in result},
            "limitations": list(limitations), "sections": sections, "result": result}


def render(document: dict) -> str:
    """Render a portable HTML snapshot with no external assets or executable input."""
    if document.get("schema") != "flexsoc.review.v1":
        raise ValueError("unsupported review schema")
    return templates.render("reporting/review/index.html.j2", payload=embedded_json(document))


def write_report(folder: Path, document: dict) -> None:
    """Create a new review directory; never replace existing reports or stage artifacts."""
    html = render(document)
    folder = folder.absolute()
    if any(path.is_symlink() for path in (folder, *folder.parents)):
        raise ValueError("unsafe review destination")
    folder.mkdir(parents=True, exist_ok=False)
    # Do not keep the complete HTML and pretty JSON in memory simultaneously.
    (folder / "index.html").write_text(html, encoding="utf-8")
    del html
    with (folder / "report.json").open("w", encoding="utf-8") as stream:
        json.dump(document, stream, indent=2, ensure_ascii=True, allow_nan=False)
        stream.write("\n")
