"""Measure the actual repaired netlist, independently of optimization estimates."""
from collections import Counter
from functools import lru_cache
import math
from pathlib import Path
import re

from flexsoc.tasks.core.pdk.liberty import liberty_groups, liberty_attr


def mapped_qor(document: dict, top: str, liberty: Path) -> dict:
    """Count instantiated leaf cells, including repeated hierarchy, and known Liberty area."""
    modules = document["modules"]
    if top not in modules:
        raise ValueError("mapped netlist has no selected top")
    library = {}
    for name, body in liberty_groups(liberty.read_text(encoding="utf-8"), "cell"):
        raw = liberty_attr(body, "area")
        area = float(raw) if raw is not None else None
        if area is not None and (not math.isfinite(area) or area < 0):
            raise ValueError(f"invalid Liberty area for {name}")
        kind = ("clock_gate" if liberty_attr(body, "clock_gating_integrated_cell") else
                "sequential" if re.search(r"\b(?:ff|ff_bank|latch|latch_bank|statetable)\s*\(", body) else
                "other_library_cell")
        if name in library:
            raise ValueError(f"duplicate Liberty cell {name}")
        library[name] = (area, kind)

    active: set[str] = set()

    @lru_cache(maxsize=None)
    def leaves(module: str) -> Counter:
        """Expand only design hierarchy; do not expand Liberty black boxes."""
        if module in active:
            raise ValueError(f"recursive mapped hierarchy: {module}")
        active.add(module)
        counts = Counter()
        for cell in modules[module].get("cells", {}).values():
            kind = cell["type"]
            attrs = modules.get(kind, {}).get("attributes", {})
            blackbox = any(str(attrs.get(key, "0")).strip("0") for key in ("blackbox", "whitebox"))
            if kind not in library and kind in modules and not blackbox:
                counts.update(leaves(kind))
            else:
                counts[kind] += 1
        active.remove(module)
        return counts

    counts = leaves(top)
    categories = Counter()
    unknown = {}
    known_area = 0.0
    for name, count in counts.items():
        area, kind = library.get(name, (None, "unclassified"))
        categories[kind] += count
        if area is None:
            unknown[name] = count
        else:
            known_area += area * count
    return {"cell_count": sum(counts.values()), "cell_types": dict(sorted(counts.items())),
            "cell_categories": dict(sorted(categories.items())), "known_cell_area": known_area,
            "cell_area": None if unknown else known_area, "area_unit": "Liberty area (technology-defined)",
            "missing_area_cells": unknown, "coverage": "PARTIAL" if unknown else "COMPLETE"}
