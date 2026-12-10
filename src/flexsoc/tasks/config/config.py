"""Own the minimal authored configuration of one independently selected run."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.config.context import RuntimeSettings
from flexsoc.tasks.config.configuration import Configuration
from flexsoc.tasks.core.evidence.store import EvidenceStore


@dataclass(frozen=True, slots=True)
class ConfigRequest:
    """Describe exactly one operation on a run configuration."""

    action: str = "read"
    run_dir: Path | None = None
    updates: Mapping[str, object] = field(default_factory=dict)
    force: bool = False
    runtime_updates: Mapping[str, object] = field(default_factory=dict)
    option: str | None = None


@dataclass(frozen=True, slots=True)
class ConfigResult:
    """Separate operation outcome, persisted settings, and Evidence state."""

    status: str
    changed: bool
    run_dir: Path
    path: Path
    saved_values: dict[str, object]
    values: dict[str, object]
    freshness: str
    integrity: str
    sha256: str
    accepted_sha256: str | None
    runtime: dict | None = None


class ConfigTask(InternalTask[ConfigResult]):
    """Create, select, update, accept and read one run's settings."""

    def __init__(self, request: ConfigRequest):
        """Keep the requested action and locate the selected run without writes."""
        self.request = request
        self.configuration = Configuration(request.run_dir)
        self.run_dir = self.configuration.run_dir
        self.path = self.configuration.path

    def run(self) -> ConfigResult:
        """Execute the requested configuration operation in one visible flow."""
        action = self.request.action

        if action == "init":
            # Create only this run's authored settings; do not accept Evidence.
            if self.path.is_symlink():
                raise ValueError(f"unsafe config path: {self.path}")
            if self.path.exists() and not self.request.force:
                raise FileExistsError(f"config already exists: {self.path}; use --force to replace")
            values = dict(self.request.updates)
            self.configuration.check(values)
            self.configuration.write(values)
            status, changed = "CREATED", True

        elif action == "update":
            # Persist changed fields, leaving the previous acceptance untouched.
            if not self.request.updates:
                raise ValueError("update requires a parameter")
            saved = self.configuration.read()
            values = {**saved, **self.request.updates}
            self.configuration.check(values)
            changed = saved != values
            if changed:
                self.configuration.write(values)
            status = "UPDATED"

        elif action == "select":
            # Validate an explicit destination; only the calling shell selects it.
            if self.request.run_dir is None:
                raise ValueError("--select requires a run directory")
            values = self.configuration.read()
            status, changed = "RESOLVED", False

        elif action in {"options", "runtime-update", "unset-option", "reset-options"}:
            # Runtime context never changes authored Config or its Evidence.
            values = self.configuration.read()
            before = RuntimeSettings(self.run_dir).read()
            if action == "options":
                runtime = before
            else:
                runtime = RuntimeSettings(self.run_dir).update(self.change_runtime)
            return self.result("READ" if action == "options" else "UPDATED",
                               before != runtime, values, runtime)

        elif action == "validate":
            # Acceptance is the only Config operation that writes Evidence.
            values = self.configuration.read()
            EvidenceStore(self.run_dir).publish("accept", "config", {".flexsoc/settings.json": self.path})
            status, changed = "VALIDATED", True

        elif action == "read":
            # Both summary and show read one existing Result without writes.
            values = self.configuration.read()
            status, changed = "READ", False

        else:
            raise ValueError(f"unknown config action: {action}")

        return self.result(status, changed, values)

    def change_runtime(self, data: dict) -> None:
        """Apply one explicit runtime action without altering authored values."""
        action = self.request.action
        if action == "reset-options":
            data.clear()
        elif action == "unset-option":
            if not self.request.option:
                raise ValueError("unset requires one option")
            key = self.request.option.removeprefix("--").replace("-", "_")
            matches = [(scope, name) for scope, options in data.items() for name in options
                       if key in {name, f"{scope}.{name}"}]
            if len(matches) != 1:
                raise ValueError("specify one existing preference (scope.option for ambiguous names)")
            scope, name = matches[0]
            del data[scope][name]
            if not data[scope]:
                del data[scope]
        else:
            updates = self.request.runtime_updates
            allowed = {"itf": {"all", "reg_iface", "tlul", "axi_lite", "axi"},
                       "level": {"L1", "L2"}, "lang": {"python", "c", "octave", "matlab"}}
            if not updates or set(updates) - (set(allowed) | {"project_root"}):
                raise ValueError("unsupported or missing runtime option")
            for name, value in updates.items():
                if name in allowed and (not isinstance(value, str) or value not in allowed[name]):
                    raise ValueError(f"invalid runtime {name}: {value}")
                if name == "project_root" and (not isinstance(value, str) or not Path(value).is_absolute()):
                    raise ValueError("runtime project_root must be an absolute path")
            data.setdefault("shared", {}).update(updates)

    def result(self, status: str, changed: bool, saved: dict[str, object],
               runtime: dict | None = None) -> ConfigResult:
        """Attach read-only Evidence state to an accurate operation outcome."""
        evidence = EvidenceStore(self.run_dir)
        entry = evidence.inspect_one("config")
        accepted = entry.inputs.get(".flexsoc/settings.json") if entry.integrity == "VERIFIED" else None
        freshness = "NOT_RUN" if entry.state == "MISSING" else entry.freshness
        integrity = entry.integrity
        return ConfigResult(status, changed, self.run_dir, self.path, saved,
                            {"version": "0.1.0", "kind": "ip", **saved}, freshness, integrity,
                            evidence.sha256(self.path), accepted, runtime)
