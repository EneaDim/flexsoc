"""Versioned, human-editable priorities for native lint diagnostic codes."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

PRIORITIES = ("P0", "P1", "P2", "P3")
TOOLS = ("slang", "verilator", "verible-syntax", "verible-lint")
POLICY_PATH = Path(__file__).with_name("priority-map.json")


def read_policy(path: Path | None = None) -> dict[str, Any]:
    """Load exactly one priority per tool/code, rejecting duplicates and typos."""
    source = path or POLICY_PATH
    doc = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or doc.get("schema") != "flexsoc.lint.priority-map.v3":
        raise ValueError(f"unsupported lint priority policy: {source}")
    if doc.get("default") not in PRIORITIES or not isinstance(doc.get("tools"), dict):
        raise ValueError(f"invalid lint priority policy: {source}")
    if set(doc["tools"]) != {"slang", "verilator", "verible-lint"}:
        raise ValueError("lint priority policy must specify all three rule catalogs")
    tables = {}
    for tool, groups in doc["tools"].items():
        if not isinstance(groups, dict) or set(groups) != set(PRIORITIES):
            raise ValueError(f"invalid priority groups for {tool}")
        codes = {}
        for priority, entries in groups.items():
            if not isinstance(entries, list):
                raise ValueError(f"lint priority {tool}/{priority} must be a list")
            for code in entries:
                if not isinstance(code, str) or not code or code.strip() != code:
                    raise ValueError(f"invalid lint code in {tool}/{priority}: {code!r}")
                if code != (code.upper() if tool == "verilator" else code.lower()):
                    raise ValueError(f"noncanonical lint code in {tool}/{priority}: {code}")
                key = code.upper()
                if key in codes:
                    raise ValueError(f"duplicate lint priority code in {tool}: {code}")
                codes[key] = priority
        tables[tool] = codes
    return {"tools": tables, "default": doc["default"]}


def classify(tool: str, code: str, severity: str, policy: Mapping[str, Any]) -> str:
    """Apply a review priority without hiding errors or unknown tool codes."""
    if str(severity).lower() in {"fatal", "error"}:
        return "P0"
    key = str(code).strip().removeprefix("-W").upper()
    return policy.get("tools", {}).get(tool, {}).get(key, policy.get("default", "P2"))
