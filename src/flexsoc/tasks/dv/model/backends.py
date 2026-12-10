"""Execute real Model Tests using the selected native language backend."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from abc import ABC, abstractmethod
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

from flexsoc.executors.process import ExecutionContext
from flexsoc.tasks.core.evidence.sources import model_files

NativeOutcome = tuple[int | None, str, str, dict[str, str], dict[str, str]]


class ModelBackend(ABC):
    """Share native execution without interpreting the stage status."""

    def __init__(self, directory: Path, model_dir: Path, timeout_s: int | None):
        """Bind execution to the authored test and model directories."""
        self.directory = directory
        self.model_dir = model_dir
        self.timeout_s = timeout_s

    @abstractmethod
    def run(self, test: Path, folder: Path) -> NativeOutcome:
        """Return native exit code, logs, observed cases and failure reasons."""

    def process(self, argv: tuple[str, ...], cwd: Path, timeout: int, folder: Path) -> subprocess.CompletedProcess[str]:
        """Run a native tool with the shared artifact destination and timeout."""
        env = dict(os.environ, FLEXSOC_MODEL_ARTIFACTS=str(folder))
        return ExecutionContext.current().processes.run(argv, cwd=cwd, env=env, timeout=self.timeout_s or timeout,
                           check=False, capture_output=True, text=True)

    def text_cases(self, output: str) -> tuple[dict[str, str], dict[str, str]]:
        """Read the native C/Octave testcase output protocol."""
        cases, reasons = {}, {}
        for line in output.splitlines():
            match = re.fullmatch(r"(PASS|FAILED|NOT_RUN) ([A-Za-z_]\w*)", line.strip())
            if match:
                state, name = match.groups()
                if name in cases:
                    raise ValueError(f"duplicate testcase result: {name}")
                cases[name] = state
                if state != "PASS":
                    reasons[name] = "Oracle not authored" if state == "NOT_RUN" else "Oracle failed; inspect log"
        return cases, reasons


class PythonBackend(ModelBackend):
    """Execute pytest and interpret its native JUnit report."""

    def __init__(self, directory: Path, model_dir: Path, timeout_s: int | None, declared_cases: tuple[str, ...]):
        """Retain authored IDs for mapping native pytest names."""
        super().__init__(directory, model_dir, timeout_s)
        self.declared_cases = declared_cases

    def run(self, test: Path, folder: Path) -> NativeOutcome:
        """Run pytest once and parse its native JUnit case report."""
        # Running from the model directory makes its authored imports available
        # without copying the model into DV or injecting global PYTHONPATH.
        result = self.process((sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider",
                               "-q", str(test), "--junitxml", str(folder / "junit.xml")),
                              self.model_dir, 180, folder)
        cases, reasons = self.junit_cases(folder / "junit.xml")
        return result.returncode, result.stdout, result.stderr, cases, reasons

    def junit_cases(self, path: Path) -> tuple[dict[str, str], dict[str, str]]:
        """Extract individual pytest outcomes without requiring JUnit from other runners."""
        cases, reasons = {}, {}
        if not path.is_file() or path.is_symlink():
            return cases, reasons
        authored_names = {name.removeprefix("python:") for name in self.declared_cases
                          if ":" not in name or name.startswith("python:")}
        named = []
        for item in ElementTree.parse(path).findall(".//testcase"):
            name = item.get("name", "")
            match = re.fullmatch(r"test_model_case\[([^\]]+)\]", name)
            name = match.group(1) if match else name
            if name.startswith("test_") and name[5:] in authored_names:
                name = name[5:]
            named.append((name, item))
        counts = Counter(name for name, _ in named)
        for name, item in named:
            if name and counts[name] > 1:
                # Native pytest may use the same test method name in different classes.
                name = f"{item.get('classname', '')}::{name}"
            if not name or name in cases:
                raise ValueError(f"missing or duplicate JUnit case: {name}")
            problem = item.find("failure")
            if problem is None:
                problem = item.find("error")
            skipped = item.find("skipped")
            cases[name] = "FAILED" if problem is not None else "NOT_RUN" if skipped is not None else "PASS"
            if problem is not None or skipped is not None:
                node = problem if problem is not None else skipped
                reasons[name] = node.get("message") or (node.text or "").strip() or "Inspect runner log"
        return cases, reasons


class CBackend(ModelBackend):
    """Compile and execute the authored C test entry point."""

    def run(self, test: Path, folder: Path) -> NativeOutcome:
        """Build with authored Makefile when present, otherwise compile simple C sources."""
        binary = folder / "model_tests"
        if (self.directory / "Makefile").is_file():
            argv = ("make", "-f", "Makefile", f"MODEL_DIR={self.model_dir}",
                    f"MODEL_TEST_ENTRY={test}", f"MODEL_TEST_BINARY={binary}")
        else:
            model = model_files(self.model_dir, ("c",))
            tests = model_files(self.directory, ("c",))
            includes = sorted({path.parent for path in (*model, *tests) if path.suffix in {".c", ".h"}})
            sources = sorted({path for path in (*model, *tests) if path.suffix == ".c"})
            argv = ("gcc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                    *(flag for directory in includes for flag in ("-I", str(directory))),
                    *map(str, sources), "-lm", "-o", str(binary))
        built = self.process(argv, self.directory, 90, folder)
        if built.returncode:
            return built.returncode, built.stdout, built.stderr, {}, {}
        if not binary.is_file() or binary.is_symlink():
            return None, built.stdout, built.stderr + "\nBuild did not create MODEL_TEST_BINARY", {}, {}
        result = self.process((str(binary),), self.directory, 90, folder)
        cases, reasons = self.text_cases(result.stdout)
        return result.returncode, built.stdout + result.stdout, built.stderr + result.stderr, cases, reasons


class MBackend(ModelBackend):
    """Execute .m tests with the explicitly selected interpreter."""

    def __init__(self, directory: Path, model_dir: Path, timeout_s: int | None, tool: str):
        """Retain the selected interpreter without fallback to another tool."""
        super().__init__(directory, model_dir, timeout_s)
        self.tool = tool

    def run(self, test: Path, folder: Path) -> NativeOutcome:
        """Execute the selected native .m interpreter without switching tools on failure."""
        sources = (*model_files(self.model_dir, ("octave",)), *model_files(self.directory, ("octave",)))
        folders = sorted({path.parent for path in sources if path.suffix == ".m"})
        if self.tool == "matlab":
            # MATLAB string literals escape single quotes by doubling them.
            search = os.pathsep.join(map(str, folders)).replace("'", "''")
            script = str(test).replace("'", "''")
            argv = ("matlab", "-batch", f"addpath('{search}'); run('{script}');")
        else:
            argv = ("octave", "--quiet", "--no-gui", "--path", os.pathsep.join(map(str, folders)), str(test))
        result = self.process(argv, self.directory, 180, folder)
        cases, reasons = self.text_cases(result.stdout)
        return result.returncode, result.stdout, result.stderr, cases, reasons
