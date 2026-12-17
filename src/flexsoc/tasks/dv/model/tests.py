"""Manage authored model tests and execute native Python, C and .m runners."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree

from flexsoc.tasks.config.config import Workspace
from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.templates.engine import templates
from flexsoc.tasks.core.evidence.sources import model_files
from flexsoc.tasks.design.model.model import ReferenceModel
from flexsoc.templates.dv.rtl.functional.support.export import _identity, validate_vectors
from flexsoc.tasks.design.soc.verification import scaffold_context

from .scenarios import LANGUAGES, ModelScenarios
from .backends import CBackend, MBackend, PythonBackend

def write_vectors(artifact_dir: Path, data: dict) -> Path:
    """Export checked values under the native Model Test artifact directory.

    This is not a PASS decision: only the native runner and Evidence can
    establish that the authored case actually passed.
    """
    validate_vectors(data)
    path = artifact_dir / "vectors" / _identity(data["case"], data["seed"])
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError(f"unsafe vector artifact path: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Reject duplicate exports rather than silently replacing another test's data.
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    return path


@dataclass(frozen=True, slots=True)
class ModelTestsRequest:
    """Describe one authored Model Tests action and its scaffold selection."""

    action: str = "summary"
    run_dir: Path | None = None
    lang: str = "python"
    force: bool = False
    tool: str = "octave"
    timeout_s: int | None = None

@dataclass(frozen=True, slots=True)
class ModelTestsResult:
    """Describe the last technical test result and its independent Evidence."""

    status: str
    changed: bool
    run_dir: Path
    summary: Path
    cases: dict[str, str]
    runners: dict[str, int | None]
    freshness: str
    integrity: str
    evidence_path: Path
    changes: dict[str, str | None]
    case_reasons: dict[str, str] = field(default_factory=dict)
    detail: str = ""
    sources: tuple[Path, ...] = ()
    model_sources: tuple[Path, ...] = ()
    html_report: Path | None = None
    execution_status: str | None = None
    acceptance_freshness: str = "UNKNOWN"
    acceptance_integrity: str = "MISSING"
    acceptance_path: Path | None = None

class ModelTestsTask(InternalTask[ModelTestsResult]):
    """Own editable test files, native executions, and the latest report."""

    def __init__(self, request: ModelTestsRequest):
        """Locate the selected run without filesystem side effects."""
        self.request = request
        self.run_dir = Workspace(request.run_dir).root
        self.model = ReferenceModel(self.run_dir)
        self.model_dir = self.model.directory
        self.directory = self.run_dir / "dv" / "model"
        self.results = self.directory / "results"
        self.summary_path = self.results / "summary.json"

    def run(self) -> ModelTestsResult:
        """Execute setup, accept, run or inspect in one chronological flow."""
        action = self.request.action
        if action == "setup":
            language = "octave" if self.request.lang == "matlab" else self.request.lang
            if language not in LANGUAGES:
                raise ValueError("invalid Model Tests scaffold language")
            files = (self.directory / f"{self.model.name()}_model_tests.{LANGUAGES[language]}",)
            ModelScenarios(self.directory, self.model_dir, self.model.name()).check_paths(files)
            self.sources()  # Check the authored tree before writing any scaffold.
            changed = self.create(files)
            status = "CREATED"
        elif action == "validate":
            files = self.sources()
            if not files:
                return self.result("NOT_RUN", False, "No authored Model Tests sources")
            EvidenceStore(self.run_dir).publish("accept", "dv/model/accepted", files)
            status, changed = "VALIDATED", True
        elif action == "run":
            return self.execute_tests()
        elif action == "summary":
            status, changed = "READ", False
        elif action in ("show", "report"):
            status, changed = "READ", False
        else:
            raise ValueError(f"unknown Model Tests action: {action}")

        return self.result(status, changed)

    def execute_tests(self) -> ModelTestsResult:
        """Run selected native backends and seal only the actual observed outcomes."""
        catalogue = ModelScenarios(self.directory, self.model_dir, self.model.name())
        groups = catalogue.groups()
        if self.request.tool not in ("octave", "matlab"):
            raise ValueError("invalid .m runner")
        if self.request.timeout_s is not None and self.request.timeout_s <= 0:
            raise ValueError("timeout must be positive")
        inputs = self.sources()
        models = self.model.sources()
        local_models = self.model.files()
        available = {language: path for language, path in groups.items()
                     if language == "python" or shutil.which(
                         ("make" if (self.directory / "Makefile").is_file() else "gcc")
                         if language == "c" else self.request.tool)}
        if not groups or not local_models or not available:
            detail = ("No Model Tests entry point" if not groups else
                      "No authored Model sources" if not local_models else
                      "No selected native runner available: " + ", ".join(
                          self.request.tool if lang == "octave" else lang for lang in groups))
            return self.result("NOT_RUN", False, detail)
        if self.results.is_symlink() or self.summary_path.is_symlink():
            raise ValueError("unsafe Model Tests result destination")
        current = {**models, **inputs}
        evidence = EvidenceStore(self.run_dir)
        if any(not path.is_file() or path.is_symlink() for path in current.values()):
            raise ValueError("required Model or Model Tests source missing")
        before = evidence.fingerprint(current)
        # Publish only the latest execution, with per-language logs and no attempts.
        if self.results.is_dir():
            folders = tuple(self.results / language for language in (*LANGUAGES, "matlab"))
            if any(folder.is_symlink() or (folder.exists() and not folder.is_dir()) for folder in folders):
                raise ValueError("unsafe Model Tests results folder")
            for folder in folders:
                if folder.is_dir():
                    shutil.rmtree(folder)
        self.results.mkdir(parents=True, exist_ok=True)
        cases, reasons, codes = {}, {}, {}
        outputs = {}
        unavailable, failed = False, False
        for language, test in groups.items():
            runner = self.request.tool if language == "octave" else language
            folder = self.results / runner
            folder.mkdir()
            try:
                if language not in available:
                    unavailable = True
                    code, stdout, stderr, observed, why = None, "", f"{runner} runner unavailable", {}, {}
                elif language == "python":
                    code, stdout, stderr, observed, why = PythonBackend(self.directory, self.model_dir, self.request.timeout_s,
                                                                     catalogue.declared_cases()).run(test, folder)
                elif language == "c":
                    code, stdout, stderr, observed, why = CBackend(self.directory, self.model_dir, self.request.timeout_s).run(test, folder)
                else:
                    code, stdout, stderr, observed, why = MBackend(self.directory, self.model_dir, self.request.timeout_s,
                                                              self.request.tool).run(test, folder)
            except subprocess.TimeoutExpired as exc:
                code, observed, why = None, {}, {}
                stdout = (exc.stdout or b"").decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
                stderr = (exc.stderr or b"").decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
                stderr += f"\n{exc}\n"
                failed = True
            except (OSError, ValueError, ElementTree.ParseError) as exc:
                code, stdout, stderr, observed, why = None, "", str(exc), {}, {}
                failed = True
            codes[runner] = code
            (folder / "stdout.log").write_text(stdout, encoding="utf-8")
            if language in available:
                failed |= code != 0 or not observed
                if code == 0 and not observed:
                    stderr += "\nNo observed test cases; zero exit is not a verification result.\n"
            (folder / "stderr.log").write_text(stderr, encoding="utf-8")
            for key, state in observed.items():
                identity = f"{runner}:{key}" if len(groups) > 1 else key
                cases[identity] = state
                if key in why:
                    reasons[identity] = why[key]
            for path in folder.rglob("*"):
                if path.is_symlink():
                    raise ValueError(f"unsafe Model Tests artifact: {path}")
                if path.is_file() and path.parent == folder / "vectors" and path.suffix == ".json":
                    # Portable artifacts are data, not a native PASS assertion.
                    # Validate them before publishing the overall Model result.
                    try:
                        vector = json.loads(path.read_text(encoding="utf-8"))
                        validate_vectors(vector)
                        if path.name != f"{vector['case']}-{vector['seed']}.json":
                            raise ValueError("vector filename disagrees with identity")
                    except (OSError, ValueError) as exc:
                        failed = True
                        with (folder / "stderr.log").open("a", encoding="utf-8") as log:
                            log.write(f"\nInvalid portable vector {path.name}: {exc}\n")
                if path.is_file() and path != folder / "model_tests":
                    outputs[path.relative_to(self.run_dir).as_posix()] = path
        test_status = ("FAILED" if failed or "FAILED" in cases.values()
                       else "NOT_RUN" if unavailable or not cases or "NOT_RUN" in cases.values()
                       else "PASS")
        # Refuse to attest a run whose authored input set changed during execution.
        if ({**self.model.sources(), **self.sources()} != current
                or evidence.fingerprint(current) != before):
            raise ValueError("Model or Model Tests sources changed during execution")
        # The summary is the public report; JUnit is only a native pytest artifact.
        report = {"schema": 1, "status": test_status, "cases": cases, "case_reasons": reasons,
                  "runners": codes, "executed_at_utc": datetime.now(timezone.utc).isoformat()}
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=self.results,
                                         prefix=".mtest-", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(report, stream, indent=2, sort_keys=True)
            stream.write("\n")
        try:
            os.replace(temporary, self.summary_path)
        finally:
            temporary.unlink(missing_ok=True)
        outputs[self.summary_path.relative_to(self.run_dir).as_posix()] = self.summary_path
        EvidenceStore(self.run_dir).publish("record", "dv/model", current, outputs)
        return self.result(test_status, True)

    def result(self, status: str, changed: bool, detail: str = "") -> ModelTestsResult:
        """Read acceptance and execution separately, preserving historical results."""
        evidence = EvidenceStore(self.run_dir).inspect_one("dv/model")
        acceptance = EvidenceStore(self.run_dir).inspect_one("dv/model/accepted")
        report = {}
        if self.summary_path.is_symlink() or self.results.is_symlink():
            raise ValueError("unsafe Model Tests report path")
        if self.summary_path.is_file():
            try:
                report = json.loads(self.summary_path.read_text(encoding="utf-8"))
                if (not isinstance(report, dict) or report.get("schema") != 1
                        or report.get("status") not in ("PASS", "FAILED", "NOT_RUN")
                        or not isinstance(report.get("cases"), dict) or not isinstance(report.get("runners"), dict)):
                    raise ValueError("invalid Model Tests report")
            except (OSError, ValueError, TypeError) as exc:
                detail, report = detail or str(exc), {}
        if status == "READ":
            status = report.get("status", "NOT_RUN") if not detail else "INVALID"
        last_execution = report.get("status")
        if detail and status == "NOT_RUN":
            report = {}  # This request did not execute; do not present old cases as current.
        pending = ModelScenarios(self.directory, self.model_dir, self.model.name()).declared_cases() if not report else ()
        cases = report.get("cases", {name: "NOT_RUN" for name in pending})
        # Before the first execution, show the authored acceptance. Once a run
        # exists, the primary freshness always describes that run.
        observed = acceptance if evidence.state == "MISSING" else evidence
        result = ModelTestsResult(status, changed, self.run_dir, self.summary_path,
                                  cases, report.get("runners", {}), observed.freshness,
                                  observed.integrity, observed.record, observed.changes,
                                  report.get("case_reasons", {}), detail,
                                  tuple(self.sources().values()), tuple(self.model.sources().values()),
                                  execution_status=last_execution,
                                  acceptance_freshness=acceptance.freshness,
                                  acceptance_integrity=acceptance.integrity,
                                  acceptance_path=acceptance.record)
        if self.request.action == "report":
            from .report import write_model_report
            destination, review = write_model_report(result, evidence, self.model.name(), ModelScenarios(self.directory, self.model_dir, self.model.name()).declared_cases())
            return replace(result, status="GENERATED", changed=True, html_report=destination,
                           execution_status=review["status"], cases=review["cases"],
                           case_reasons=review["reasons"], runners=review["runners"])
        return result

    def create(self, files: tuple[Path, ...]) -> bool:
        """Render only missing or explicitly overwritten test and scenario files."""
        pending = tuple(path for path in files if self.request.force or not path.exists())
        if not pending:
            return False
        top = self.model.name()
        language = "matlab" if self.request.lang == "octave" else self.request.lang
        context = scaffold_context(self.run_dir, required=False) if language == "python" else {}
        self.directory.mkdir(parents=True, exist_ok=True)
        for path in pending:
            template = f"dv/model/tests/{language}/model_tests.{path.suffix[1:]}.j2"
            content = templates.render(template, top=top, soc=context)
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                             prefix=".mtest-", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(content)
            try:
                os.replace(temporary, path)
            finally:
                temporary.unlink(missing_ok=True)
        return True

    def sources(self) -> dict[str, Path]:
        """Inventory the entire authored test source set, including data."""
        return {path.relative_to(self.run_dir).as_posix(): path for path in model_files(self.directory)}
