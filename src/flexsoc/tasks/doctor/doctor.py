"""Inspect local tool versions against the pinned toolchain inventory."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from flexsoc.executors.process import ExecutionContext
from flexsoc.tasks.base import InternalTask

# Lock keys and the appropriate read-only version arguments for installed tools.
PROBES = (
    ("VERILATOR", "verilator", ("--version",)),
    ("SLANG", "slang", ("--version",)),
    ("VERIBLE", "verible-verilog-syntax", ("--version",)),
    ("VERIBLE", "verible-verilog-lint", ("--version",)),
    ("IVERILOG", "iverilog", ("-V",)),
    ("YOSYS", "yosys", ("-V",)),
    ("SBY", "sby", ("--version",)),
    ("EQY", "eqy", ("--version",)),
    ("BITWUZLA", "bitwuzla", ("--version",)),
    ("BOOLECTOR", "boolector", ("--version",)),
    ("OPENSTA", "sta", ("-version",)),
    ("GTKWAVE", "gtkwave", ("--version",)),
    ("SURFER", "surfer", ("--version",)),
    ("SV2V", "sv2v", ("--version",)),
    ("OPENROAD", "openroad", ("-version",)),
    ("KLAYOUT", "klayout", ("-v",)),
)


@dataclass(frozen=True, slots=True)
class DoctorRequest:
    """Identify the repository whose installed toolchain is inspected."""

    project_root: Path


@dataclass(frozen=True, slots=True)
class ToolStatus:
    """Describe an installed tool and its comparison with the lock."""

    name: str
    expected: str
    found: str
    status: str
    executable: str | None
    resolved: str | None = None


@dataclass(frozen=True, slots=True)
class DoctorResult:
    """Return all tool observations without modifying the environment."""

    lock_path: Path
    tools: tuple[ToolStatus, ...]

    @property
    def ok(self) -> bool:
        """Indicate that all comparable pinned tools match and are present."""
        return all(item.status not in {"MISSING", "MISMATCH"} for item in self.tools)


class DoctorTask(InternalTask[DoctorResult]):
    """Read locked versions, probe each executable and report mismatches."""

    def __init__(self, request: DoctorRequest):
        """Store the requested repository root."""
        self.request = request

    def run(self) -> DoctorResult:
        """Read the lock and probe each listed executable once."""
        lock_path = self.request.project_root.expanduser().resolve() / "src/flexsoc/tasks/core/toolchain/toolchain.lock"
        if not lock_path.is_file():
            raise FileNotFoundError(f"toolchain lock missing: {lock_path}")
        pinned = dict(line.strip().split("=", 1) for line in lock_path.read_text(encoding="utf-8").splitlines()
                      if line.strip() and not line.lstrip().startswith("#") and "=" in line)
        rows: list[ToolStatus] = []
        for key, executable, args in PROBES:
            expected = pinned.get(f"{key}_VERSION") or pinned.get(f"{key}_REF_PREFIX")
            if not expected:
                continue
            found_path = shutil.which(executable)
            if found_path is None:
                rows.append(ToolStatus(executable, expected, "—", "MISSING", None))
                continue
            command = (found_path, *args)
            if key == "GTKWAVE" and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
                xvfb = shutil.which("xvfb-run")
                if xvfb:
                    command = (xvfb, "-a", *command)
            try:
                completed = ExecutionContext.current().processes.run(command, capture_output=True,
                                           text=True, timeout=5, check=False)
                output = "\n".join((completed.stdout, completed.stderr)).strip()
            except (OSError, subprocess.TimeoutExpired):
                output = ""
                completed = None
            # Version banners establish released versions, but a source pin
            # can also be checked against an abbreviated Git revision banner.
            number = re.search(r"(?<![0-9])" + re.escape(expected) + r"(?![\w.])", output, re.I)
            revision = (re.search(r"(?im)^\s*([0-9a-f]{7,40})\s*$", output)
                        or re.search(r"(?i)(?:-g|\bg)([0-9a-f]{7,40})\b", output))
            if completed is None or completed.returncode != 0 or not output:
                state = "UNKNOWN"
            elif key + "_VERSION" not in pinned:
                state = "UNKNOWN"
                if revision and re.fullmatch(r"[0-9a-fA-F]{7,40}", expected):
                    observed = revision.group(1).lower()
                    pin = expected.lower()
                    state = "OK" if observed.startswith(pin) or pin.startswith(observed) else "MISMATCH"
            elif number:
                state = "OK"
            elif re.search(r"\d+(?:\.\d+)+(?:[-+][\w.-]+)?", output):
                state = "MISMATCH"
            else:
                state = "UNKNOWN"
            rows.append(ToolStatus(executable, expected, output.splitlines()[0] if output else "—",
                                   state, found_path, str(Path(found_path).resolve())))
        return DoctorResult(lock_path, tuple(rows))
