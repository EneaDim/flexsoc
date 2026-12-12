"""Own the minimal authored configuration of one independently selected run."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
from typing import Mapping

from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.config.context import RuntimeSettings, WORKSPACE_ENV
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
    clocks: tuple[tuple[str, str], ...] = ()
    resets: tuple[tuple[str, str, str], ...] = ()
    periods: tuple[tuple[str, float], ...] = ()
    asynchronous: tuple[tuple[str, str], ...] = ()
    synchronous: tuple[tuple[str, str], ...] = ()
    discover_interface: str | None = None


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
        run_dir = request.run_dir
        if request.action == "init" and run_dir is None and not os.environ.get(WORKSPACE_ENV):
            run_dir = Path.cwd()
        self.configuration = Configuration(run_dir)
        self.run_dir = self.configuration.run_dir
        self.path = self.configuration.path

    def run(self) -> ConfigResult:
        """Execute the requested configuration operation in one visible flow."""
        action = self.request.action
        request = self.request
        edits = bool(request.clocks or request.resets or request.periods or
                     request.asynchronous or request.synchronous)
        if (edits or request.discover_interface) and action != "update":
            raise ValueError("hardware edits require an update operation")
        if request.discover_interface and (edits or request.updates):
            raise ValueError("review discovered candidates before explicit edits")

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
            if not (request.updates or edits or request.discover_interface):
                raise ValueError("update requires a parameter")
            saved = self.configuration.read()
            values = {**saved, **self.request.updates}
            if edits or request.discover_interface:
                self.edit_hardware(values)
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
            EvidenceStore(self.run_dir).publish("accept", "config", {self.path.relative_to(self.run_dir).as_posix(): self.path})
            status, changed = "VALIDATED", True

        elif action == "read":
            # Both summary and show read one existing Result without writes.
            values = self.configuration.read()
            status, changed = "READ", False

        else:
            raise ValueError(f"unknown config action: {action}")

        return self.result(status, changed, values)

    def edit_hardware(self, values: dict) -> None:
        """Apply explicit edits as one transaction, without accepting Evidence."""
        request = self.request
        domains = {item["name"]: dict(item) for item in values.get("clock_domains", ())}
        if request.discover_interface:
            # Graph owns elaboration. Only a current verified observation may seed intent.
            from flexsoc.tasks.design.rtl.graph.graph import Graph
            from flexsoc.tasks.design.rtl.graph.clock_reset import discovered_domains

            runtime = RuntimeSettings(self.run_dir).read().get("shared", {})
            project = runtime.get("project_root")
            graph = Graph(self.run_dir, request.discover_interface,
                          Path(project) if project else None).inspect()
            if graph.status != "CLEAN" or graph.integrity != "VERIFIED":
                raise ValueError(f"Graph is {graph.status}; run fx graph --run --itf {request.discover_interface}")
            for candidate in discovered_domains(graph.ports, graph.events):
                existing = next((d for d in domains.values() if d["clock"] == candidate["clock"]), None)
                if existing is not None:
                    if "reset" not in existing and "reset" in candidate:
                        existing.update(reset=candidate["reset"], reset_polarity=candidate["reset_polarity"])
                    continue
                if candidate["name"] in domains:
                    raise ValueError(f"discovered domain name conflicts: {candidate['name']}")
                domains[candidate["name"]] = candidate
        for name, clock in request.clocks:
            if name in domains and domains[name]["clock"] != clock:
                raise ValueError(f"domain {name} already uses {domains[name]['clock']}; edit settings to rebind it")
            domains.setdefault(name, {"name": name, "clock": clock})
        for name, reset, polarity in request.resets:
            if name not in domains:
                raise ValueError(f"unknown clock domain: {name}")
            if polarity not in {"low", "high"}:
                raise ValueError(f"invalid reset polarity: {polarity}")
            domains[name].update(reset=reset, reset_polarity=f"active_{polarity}")
        for name, period in request.periods:
            if name not in domains:
                raise ValueError(f"unknown clock domain: {name}")
            domains[name]["period_ns"] = period
        relations = {frozenset(item["clocks"]): dict(item)
                     for item in values.get("clock_relationships", ())}
        requested = set()
        for relation, pairs in (("asynchronous", request.asynchronous),
                                ("synchronous", request.synchronous)):
            for first, second in pairs:
                if first not in domains or second not in domains or first == second:
                    raise ValueError(f"invalid clock relationship domains: {first}, {second}")
                clocks = [domains[first]["clock"], domains[second]["clock"]]
                key = frozenset(clocks)
                if key in requested:
                    raise ValueError(f"duplicate clock relationship edit: {first}, {second}")
                requested.add(key)
                relations[key] = {"clocks": clocks, "relation": relation}
        if domains:
            values["clock_domains"] = list(domains.values())
        if relations:
            values["clock_relationships"] = list(relations.values())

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
                       "lang": {"python", "c", "octave", "matlab"}}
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
        accepted = entry.inputs.get(self.path.relative_to(self.run_dir).as_posix()) if entry.integrity == "VERIFIED" else None
        freshness = "NOT_RUN" if entry.state == "MISSING" else entry.freshness
        integrity = entry.integrity
        return ConfigResult(status, changed, self.run_dir, self.path, saved,
                            {"version": "0.1.0", "kind": "ip", **saved}, freshness, integrity,
                            evidence.sha256(self.path), accepted, runtime)
