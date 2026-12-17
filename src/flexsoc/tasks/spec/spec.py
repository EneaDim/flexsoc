"""Create, accept, and inspect a run's authored Spec documents."""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml

from flexsoc.tasks.config.config import Workspace
from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.core.evidence.sources import customer_files, spec_files
from flexsoc.templates.engine import templates

DOCUMENTS = ("cds.md", "tds.md", "requirements.yaml", "testplan.yaml")


@dataclass(frozen=True, slots=True)
class SpecRequest:
    """Identify one Spec operation, scaffold choice, and optional run."""

    action: str = "summary"
    run_dir: Path | None = None
    force: bool = False


@dataclass(frozen=True, slots=True)
class SpecResult:
    """Report authored document paths, changes, and recorded Evidence state."""

    status: str
    changed: bool
    run_dir: Path
    files: tuple[Path, ...]
    freshness: str
    integrity: str
    evidence_path: Path
    requirements: dict
    testpoints: dict
    issues: tuple[str, ...]
    errors: tuple[str, ...]


class UniqueLoader(yaml.SafeLoader):
    """Read YAML mappings without silently discarding duplicate keys."""

    def construct_mapping(self, node, deep=False):
        """Reject duplicate keys in structured authored documents."""
        self.flatten_mapping(node)
        mapping = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, (str, int, float, bool, type(None))):
                raise ValueError("unsupported YAML mapping key")
            if key in mapping:
                raise ValueError(f"duplicate YAML key: {key}")
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping


# These are supported interface-scoped L2 gates; DFT is explicitly allocated.
# Neither an arbitrary stage name nor Qualification itself is an allocation.
L2_GATE_LABELS = {
    "graph": "Graph / Filelist", "sdc": "SDC", "lint": "Lint",
    "cdc": "CDC", "rdc": "RDC", "formal": "Formal",
    "functional": "RTL tests / Trace", "coverage": "Coverage", "dft": "DFT",
}


def qualification_gates(raw: object, level: str | None, label: str) -> list[str]:
    """Validate explicitly allocated existing gates; absent means RTL-only trace."""
    if raw is None:
        return []
    if (level != "L2" or not isinstance(raw, list) or not raw or
            any(not isinstance(gate, str) or gate not in L2_GATE_LABELS for gate in raw) or
            len(set(raw)) != len(raw)):
        raise ValueError(f"{label}: invalid L2 qualification_gates")
    return raw


@dataclass(frozen=True)
class SpecDocuments:
    """Relate CDS, TDS, requirements and testplan with declared references."""

    root: Path

    def ids(self, path: Path, prefix: str) -> list[str]:
        """Read unique Markdown heading identifiers of the requested kind."""
        content = path.read_text(encoding="utf-8")
        names = re.findall(r"^#{2,4}\s+(" + re.escape(prefix) + r"-\d{3})\b", content, re.M)
        if len(names) != len(set(names)):
            raise ValueError(f"duplicate {prefix} headings in {path}")
        return names

    def refs(self, raw: object, label: str) -> list[str]:
        """Reject missing, duplicate and malformed authored references."""
        if (not isinstance(raw, list) or not raw or
                any(not isinstance(item, str) or not item.strip() for item in raw) or
                len(set(raw)) != len(raw)):
            raise ValueError(f"{label}: expected non-empty unique references")
        return raw

    def read(self) -> dict:
        """Observe each document independently; report gaps without inventing links."""
        issues = []
        errors = []

        def observe(name, reader, default):
            """Read an independent document, retaining a diagnostic on failure."""
            try:
                path = self.root / name
                if any(part.is_symlink() for part in (path, *path.parents)):
                    raise ValueError("unsafe document path")
                if not path.exists():
                    issues.append(f"{name}: missing document")
                    return default
                return reader(path)
            except (OSError, ValueError, TypeError, KeyError, yaml.YAMLError) as exc:
                errors.append(f"{name}: {exc}")
                return default

        try:
            files = spec_files(self.root)
        except (OSError, ValueError) as exc:
            files = ()
            errors.append(str(exc))
        customers = customer_files(self.root, files)
        cds = []
        if self.root / "cds.md" in customers:
            # Legacy concept IDs are optional. A customer document is not a
            # FlexSoC-authored schema; ambiguous IDs must not resolve links.
            try:
                cds = self.ids(self.root / "cds.md", "CDS")
            except (OSError, ValueError):
                pass
        paths = {path.relative_to(self.root).as_posix() for path in customers}
        if not customers:
            issues.append("cds.md or cds/: missing customer documentation")

        def technical(path):
            """Read technical headings and their declared concept references."""
            tds = self.ids(path, "TDS")
            markdown = path.read_text(encoding="utf-8")
            headings = list(re.finditer(r"^#{2,4}\s+(TDS-\d{3})\b[^\n]*", markdown, re.M))
            mapping = {}
            if not tds:
                issues.append("tds.md: no TDS identifiers declared")
            for index, match in enumerate(headings):
                end = headings[index + 1].start() if index + 1 < len(headings) else len(markdown)
                declaration = re.search(r"^CDS refs:\s*(.+)$", markdown[match.end():end], re.M)
                name = match.group(1)
                try:
                    if declaration is None:
                        raise ValueError(f"{name}: missing CDS refs")
                    links = self.refs([part.strip() for part in declaration.group(1).split(",")], name)
                    valid = [link for link in links if link in cds or
                             link.partition("#")[0] in paths]
                    if len(valid) != len(links):
                        issues.append(f"{name}: unknown CDS reference")
                    mapping[name] = valid
                except ValueError as exc:
                    issues.append(str(exc))
                    mapping[name] = []
            return tds, mapping

        tds, tds_to_cds = observe("tds.md", technical, ([], {}))

        def entries(path, key):
            """Read an authored YAML inventory without assuming it exists."""
            data = yaml.load(path.read_text(encoding="utf-8"), Loader=UniqueLoader)
            if not isinstance(data, Mapping) or not isinstance(data.get(key), list):
                raise ValueError(f"expected {key} list")
            seen = set()
            for item in data[key]:
                if not isinstance(item, Mapping) or not isinstance(item.get("id"), str) or not item["id"].strip():
                    raise ValueError(f"invalid {key} identifier")
                if item["id"] in seen:
                    raise ValueError(f"duplicate {key} identifier: {item['id']}")
                seen.add(item["id"])
            return data[key]

        req_to_tds = {}
        requirements = {}
        for item in observe("requirements.yaml", lambda path: entries(path, "requirements"), []):
            try:
                name = item["id"]
                raw = item.get("spec_refs")
                links = [] if raw is None or raw == [] else self.refs(raw, name)
                if not links:
                    issues.append(f"{name}: missing technical reference")
                if any(link not in tds for link in links):
                    issues.append(f"{name}: unknown technical reference")
                statement = item.get("statement", "")
                if not isinstance(statement, str):
                    raise ValueError(f"{name}: invalid statement")
                if not statement.strip():
                    issues.append(f"{name}: missing requirement statement")
                requirements[name] = {"spec_refs": links, "statement": statement}
                req_to_tds[name] = [link for link in links if link in tds]
            except ValueError as exc:
                errors.append(str(exc))
        if not req_to_tds:
            issues.append("no requirements declared")
        items = {}
        testpoints = {}
        for item in observe("testplan.yaml", lambda path: entries(path, "items"), []):
            try:
                name = item["id"]
                raw = item.get("requirements")
                links = [] if raw is None or raw == [] else self.refs(raw, name)
                if not links:
                    issues.append(f"{name}: missing requirement allocation")
                if any(link not in req_to_tds for link in links):
                    issues.append(f"{name}: unknown requirement")
                models, rtl = item.get("model_cases", []), item.get("tests", [])
                models = [] if models is None else models
                rtl = [] if rtl is None else rtl
                for label, cases in (("model_cases", models), ("tests", rtl)):
                    if not isinstance(cases, list) or any(not isinstance(case, str) or not case for case in cases):
                        raise ValueError(f"{name}: invalid {label}")
                level = item.get("qualification_level")
                if level is not None and level not in ("L1", "L2", "L3", "L4", "L5"):
                    raise ValueError(f"{name}: unsupported qualification level")
                gates = qualification_gates(item.get("qualification_gates"), level, name)
                description = item.get("description", "")
                if not isinstance(description, str):
                    raise ValueError(f"{name}: invalid description")
                items[name] = {"requirements": links, "model_cases": models, "rtl_tests": rtl, "level": level}
                if gates:
                    items[name]["qualification_gates"] = gates
                testpoints[name] = {"requirements": links, "description": description,
                                    "qualification_level": level, "model_cases": models,
                                    "tests": rtl, "qualification_gates": gates}
            except ValueError as exc:
                errors.append(str(exc))
        if not items:
            issues.append("no testplan items declared")
        return {"files": files, "cds": cds, "tds": tds, "tds_to_cds": tds_to_cds,
                "requirements_to_tds": req_to_tds, "testplan": items,
                "requirements": requirements, "testpoints": testpoints,
                "errors": errors, "issues": issues + errors}


class SpecTask(InternalTask[SpecResult]):
    """Own one Spec bundle without requiring Config, Model, RTL, or Trace."""

    def __init__(self, request: SpecRequest):
        """Keep the request and resolve its selected run without writing."""
        self.request = request
        self.run_dir = Workspace(request.run_dir).root
        self.directory = self.run_dir / "spec"
        self.files = tuple(self.directory / name for name in DOCUMENTS)

    def run(self) -> SpecResult:
        """Handle setup, acceptance, or a read-only view in workflow order."""
        action = self.request.action
        changed = False
        if action == "setup":
            # Never follow indirect paths or accept an authoring scaffold.
            changed = self.create()
            status = "CREATED"
        elif action == "validate":
            status = "VALIDATED"
        elif action in ("summary", "show"):
            status = "READ"
        else:
            raise ValueError(f"unknown Spec action: {action}")

        documents = SpecDocuments(self.directory).read()
        files = documents["files"]
        if action == "validate":
            if documents["errors"]:
                status = "INVALID"
            elif not files:
                status = "MISSING"
            else:
                inputs = {path.relative_to(self.run_dir).as_posix(): path for path in files}
                EvidenceStore(self.run_dir).publish("accept", "spec", inputs)
                changed = True
        evidence = EvidenceStore(self.run_dir).inspect_one("spec")
        return SpecResult(status, changed, self.run_dir, files,
                          evidence.freshness, evidence.integrity, evidence.record,
                          documents["requirements"], documents["testpoints"],
                          tuple(documents["issues"]), tuple(documents["errors"]))

    def create(self) -> bool:
        """Render the generic four-document scaffold without losing edits."""
        inventory = spec_files(self.directory)
        if any(path.exists() and not path.is_file() for path in self.files):
            raise ValueError("unsafe specification destination")
        name = self.run_dir.name
        settings = Workspace(self.run_dir).metadata / "settings.json"
        if settings.is_file() and not settings.is_symlink():
            data = json.loads(settings.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("name"), str):
                name = data["name"]
        context = {"ip_name": name}
        pending = [path for path in self.files if self.request.force or not path.exists()]
        if customer_files(self.directory, inventory) and not self.files[0].exists():
            pending = [path for path in pending if path != self.files[0]]
        if not pending:
            return False
        self.directory.mkdir(parents=True, exist_ok=True)
        for target in pending:
            content = templates.render(f"spec/{target.name}.j2", **context)
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=self.directory,
                                             prefix=".spec-", delete=False) as stream:
                temp = Path(stream.name)
                stream.write(content)
            try:
                os.replace(temp, target)
            finally:
                temp.unlink(missing_ok=True)
        return True
