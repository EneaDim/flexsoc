"""Attest L1–L4 qualification from existing scoped evidence."""
from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.config.context import Workspace
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.core.evidence.sources import customer_files
from flexsoc.tasks.core.trace.trace import TraceRequest, Trace
from flexsoc.tasks.design.rtl.interfaces import IP_INTERFACES


# L1 publication and evaluation use the same explicit Evidence scope.
L1_STAGES = (
    ("config", "Config", "ACCEPTED"),
    ("spec", "Specification", "ACCEPTED"),
    ("design/model", "Reference model", "ACCEPTED"),
    ("dv/model/accepted", "Model Tests acceptance", "ACCEPTED"),
    ("dv/model", "Model Tests execution", "RECORDED"),
    ("trace", "Traceability", "RECORDED"),
)


@dataclass(frozen=True)
class QualifyRequest:
    """Identify the qualification action, run and supported level."""

    action: str = "summary"
    run_dir: Path | None = None
    level: str = "L1"
    interface: str = "all"
    test: str = "smoke"


@dataclass(frozen=True)
class QualifyResult:
    """Describe the qualification decision and exact artifact snapshot."""

    status: str
    level: str
    run_dir: Path
    report: Path
    checks: dict[str, str]
    issues: tuple[str, ...]
    interfaces: tuple[str, ...] = IP_INTERFACES
    workload: str | None = None


class L1Policy:
    """Evaluate L1 gates and collect the exact qualified Evidence closure."""

    def __init__(self, run_dir: Path):
        """Bind the policy to one selected workspace."""
        self.run_dir = run_dir

    read_json = staticmethod(EvidenceStore.read_json)

    def evaluate(self):
        """Evaluate the common functional gates without generating any artifact."""
        checks = {}
        issues = []
        evidence = EvidenceStore(self.run_dir)
        config_path = (evidence.workspace.metadata / "settings.json").relative_to(self.run_dir)
        required_inputs = {"config": {config_path.as_posix()},
                           "spec": {f"spec/{name}" for name in ("tds.md", "requirements.yaml", "testplan.yaml")}}
        for stage, label, expected in L1_STAGES:
            if stage == "trace":
                continue  # Trace also checks newly appearing dependencies below.
            entry = evidence.inspect_one(stage)
            valid = (entry.state, entry.freshness, entry.integrity) == (expected, "CLEAN", "VERIFIED")
            valid = valid and required_inputs.get(stage, set()) <= entry.inputs.keys()
            if stage == "spec":
                root = self.run_dir / "spec"
                valid = valid and bool(customer_files(root, tuple(self.run_dir / name for name in entry.inputs)))
            if stage == "dv/model" and "dv/model/results/summary.json" not in entry.outputs:
                valid = False
            checks[label] = "PASS" if valid else "FAIL"
            if not valid:
                issues.append(f"{label}: expected {expected}/CLEAN/VERIFIED and required artifacts; "
                              f"observed {entry.state}/{entry.freshness}/{entry.integrity}")
        test_file = self.run_dir / "dv" / "model" / "results" / "summary.json"
        try:
            tests = self.read_json(test_file)
            if (tests.get("schema") != 1 or tests.get("status") != "PASS" or
                    not isinstance(tests.get("cases"), dict) or not tests["cases"] or
                    any(value != "PASS" for value in tests["cases"].values())):
                raise ValueError("Model Tests contain invalid, failed, unexecuted or no cases")
            checks["Technical tests"] = "PASS"
        except (ValueError, TypeError, KeyError, OSError) as exc:
            checks["Technical tests"] = "FAIL"
            issues.append(str(exc))
        try:
            trace = Trace(TraceRequest("summary", self.run_dir)).inspect()
            if (trace.freshness, trace.integrity) != ("CLEAN", "VERIFIED"):
                raise ValueError(f"Traceability: expected CLEAN/VERIFIED, got {trace.freshness}/{trace.integrity}")
            checks["Traceability"] = "PASS"
            if trace.issues:
                raise ValueError("Trace contains unresolved observations: " + "; ".join(trace.issues))
            rows = trace.rows
            if not rows:
                raise ValueError("no traceability rows")
            if any(row["level"] not in ("L1", "L2", "L3", "L4", "L5") for row in rows):
                raise ValueError("every testplan item needs an explicit qualification_level")
            l1 = [row for row in rows if row["level"] == "L1"]
            if not l1 or any(not row["model_cases"] or any(
                    state != "PASS" for state in row["model_cases"].values()) for row in l1):
                raise ValueError("an L1 item is untested, failed, or not mapped")
            if trace.unmapped:
                raise ValueError("unmapped executed model test cases")
            checks["L1 coverage"] = "PASS"
        except (ValueError, TypeError, KeyError, OSError) as exc:
            checks.setdefault("Traceability", "FAIL")
            checks["L1 coverage"] = "FAIL"
            issues.append(str(exc))
        return checks, issues

    def snapshot(self) -> dict[str, str]:
        """Collect only the local closure of the required, current L1 records."""
        evidence = EvidenceStore(self.run_dir)
        files = {}
        for stage, _, state in L1_STAGES:
            entry = evidence.inspect_one(stage)
            if (entry.state, entry.freshness, entry.integrity) != (state, "CLEAN", "VERIFIED"):
                raise ValueError(f"{stage}: evidence changed during qualification")
            for name, digest in {**entry.inputs, **entry.outputs}.items():
                if name in files and files[name] != digest:
                    raise ValueError(f"conflicting qualification fingerprints: {name}")
                files[name] = digest
            for path in (entry.record, entry.record.with_suffix(".sha256")):
                name = path.relative_to(self.run_dir).as_posix()
                files[name] = evidence.sha256(evidence.checked_file(name))
        return files


ASIC_POLICIES = {"L3": "flexsoc-l3-v2", "L4": "flexsoc-l4-v1"}


class Qualification:
    """Read and verify a scoped attestation without publishing a decision."""

    read_json = staticmethod(EvidenceStore.read_json)

    def __init__(self, request: QualifyRequest):
        """Resolve the selected run and its qualification location."""
        self.request = request
        self.run_dir = Workspace(request.run_dir).root
        if request.level not in ("L1", "L2", "L3", "L4") or request.interface not in (*IP_INTERFACES, "all"):
            raise ValueError("unsupported qualification level or interface")
        if request.level in ("L3", "L4") and (request.interface == "all" or not re.fullmatch(r"[A-Za-z_]\w*", request.test)):
            raise ValueError(f"{request.level} requires one IP interface and a valid workload name")
        self.workload = request.test if request.level in ("L3", "L4") else None
        self.interfaces = IP_INTERFACES if request.interface == "all" else (request.interface,)
        folder = Workspace(self.run_dir).metadata / "qualification" / request.level
        if request.interface != "all":
            folder /= request.interface
        if self.workload is not None:
            folder /= self.workload
        self.path = folder / "qualification.json"
        self.seal = self.path.with_suffix(".sha256")
        if any(path.is_symlink() for path in (self.path, self.seal, *self.path.parents)
               if path.is_relative_to(self.run_dir)):
            raise ValueError("unsafe qualification path")

    def inspect(self) -> QualifyResult:
        """Verify a stored decision against the current scoped policy."""
        action = self.request.action
        level = self.request.level
        if action not in ("summary", "show"):
            raise ValueError(f"unsupported qualification action: {action}")
        if not self.path.exists() and not self.seal.exists():
            return QualifyResult("NOT_RUN", level, self.run_dir, self.path, {},
                                 ("Qualification has not been evaluated",), self.interfaces, self.workload)
        try:
            document = self.read_json(self.path)
            if (document.get("schema"), document.get("level"), document.get("interface"), document.get("interfaces")) != (
                    2, level, self.request.interface, list(self.interfaces)):
                raise ValueError("qualification level or interface scope mismatch")
            if level in ("L3", "L4") and document.get("workload") != self.workload:
                raise ValueError("qualification workload scope mismatch")
            status = document.get("status")
            if status not in ("QUALIFIED", "FAILED") or not isinstance(document.get("checks"), dict) or not isinstance(document.get("issues"), list):
                raise ValueError("invalid stored qualification decision")
            checks = dict(document["checks"])
            issues = list(document["issues"])
            if any(not isinstance(value, str) for value in (*checks.values(), *issues)):
                raise ValueError("invalid qualification diagnostics")
        except (ValueError, OSError, TypeError, KeyError) as exc:
            return QualifyResult("INVALID", level, self.run_dir, self.path, {}, (str(exc),), self.interfaces, self.workload)
        if status == "QUALIFIED":
            try:
                self.verify(document)
            except (ValueError, OSError, KeyError, TypeError) as exc:
                status = "STALE" if str(exc).startswith("qualified source snapshot is STALE") else "INVALID"
                checks["Current snapshot"] = status
                issues.append(str(exc))
        return QualifyResult(status, level, self.run_dir, self.path, checks, tuple(issues), self.interfaces, self.workload)

    def verify(self, document: dict) -> None:
        """Validate the attestation seal and current source snapshot."""
        if document.get("schema") != 2 or document.get("level") != self.request.level or document.get("status") != "QUALIFIED" or document.get("interface") != self.request.interface or document.get("interfaces") != list(self.interfaces):
            raise ValueError("no qualified attestation for this scope")
        if self.seal.is_symlink() or not self.seal.is_file() or self.seal.read_text().strip() != EvidenceStore.sha256(self.path):
            raise ValueError("qualification attestation seal mismatch")
        if self.request.level == "L1":
            policy = L1Policy(self.run_dir)
            _, issues = policy.evaluate()
            if issues or document.get("files") != policy.snapshot():
                raise ValueError("qualified source snapshot is STALE")
        elif self.request.level == "L2":
            if document.get("policy") != "flexsoc-l2-v4":
                raise ValueError("qualified source snapshot is STALE: L2 policy changed; run fx qualify --run")
            # Workspace origin is execution provenance. Current qualification
            # still requires every technical gate and the entire sealed inventory.
            from .l2 import L2Policy
            _, issues, files, external = L2Policy(self).evaluate()
            if issues or document.get("files") != files or document.get("external_files") != external:
                raise ValueError("qualified source snapshot is STALE" + (": " + "; ".join(issues) if issues else ""))
        else:
            if document.get("workload") != self.workload or document.get("policy") != ASIC_POLICIES[self.request.level]:
                raise ValueError("qualified source snapshot is STALE: ASIC scope or policy changed")
            from .asic import AsicPolicy
            checks, issues, files, external = AsicPolicy(self).evaluate()
            if (issues or document.get("files") != files or document.get("external_files") != external
                    or document.get("checks") != checks):
                raise ValueError("qualified source snapshot is STALE" + (": " + "; ".join(issues) if issues else ""))


class QualifyTask(InternalTask[QualifyResult]):
    """Evaluate and seal an explicit decision for the selected scope."""

    def __init__(self, request: QualifyRequest):
        """Bind the attestation identity without writing anything."""
        self.qualification = Qualification(request)

    def run(self) -> QualifyResult:
        """Publish an explicit decision or inspect the existing attestation."""
        action = self.qualification.request.action
        level = self.qualification.request.level
        if action == "run":
            if level == "L1":
                policy = L1Policy(self.qualification.run_dir)
                checks, issues = policy.evaluate()
                files, external = {}, {}
                if not issues:
                    try:
                        files = policy.snapshot()
                    except (OSError, ValueError, KeyError, TypeError) as exc:
                        checks["Snapshot"] = "FAIL"
                        issues.append(str(exc))
            elif level == "L2":
                from .l2 import L2Policy
                checks, issues, files, external = L2Policy(self.qualification).evaluate()
            else:
                from .asic import AsicPolicy
                checks, issues, files, external = AsicPolicy(self.qualification).evaluate()
            status = "FAILED" if issues else "QUALIFIED"
            document = {"schema": 2, "policy": {"L1": "flexsoc-l1-v2", "L2": "flexsoc-l2-v4", **ASIC_POLICIES}[level], "level": level,
                        "interface": self.qualification.request.interface, "interfaces": list(self.qualification.interfaces),
                        "status": status, "checks": checks, "issues": issues,
                        "files": files if not issues else {}, "external_files": external if not issues else {}}
            if level in ("L3", "L4"):
                document["workload"] = self.qualification.workload
            if level == "L2":
                document["origin"] = str(self.qualification.run_dir)
            self.write(self.qualification.path, document)
            if issues:
                self.qualification.seal.unlink(missing_ok=True)
            else:
                self.write_seal()
            return QualifyResult(status, level, self.qualification.run_dir, self.qualification.path, checks, tuple(issues), self.qualification.interfaces, self.qualification.workload)
        return self.qualification.inspect()

    def write(self, path: Path, data: dict) -> None:
        """Atomically publish an attestation or diagnostic report."""
        if any(parent.is_symlink() for parent in (path, *path.parents) if parent.is_relative_to(self.qualification.run_dir)):
            raise ValueError("unsafe qualification destination")
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, indent=2, sort_keys=True)
            stream.write("\n")
        try:
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    def write_seal(self) -> None:
        """Seal a successful attestation using SHA-256."""
        if self.qualification.seal.is_symlink():
            raise ValueError("unsafe qualification seal")
        self.qualification.seal.write_text(EvidenceStore.sha256(self.qualification.path) + "\n", encoding="ascii")
