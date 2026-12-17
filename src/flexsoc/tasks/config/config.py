"""Resolve workspace context, own authored Config, and manage runtime preferences."""
from __future__ import annotations

import fcntl
import json
import math
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Callable, Mapping

from flexsoc.tasks.base import InternalTask


# Workspace selection and operational preferences (not authored hardware intent).
WORKSPACE_ENV = "FLEXSOC_WS"
METADATA_DIR = ".fx"
HISTORICAL_METADATA_DIR = ".flexsoc"


@dataclass(frozen=True, slots=True, init=False)
class Workspace:
    """Resolve explicit, current-directory or fallback shell workspace context."""

    root: Path

    def __init__(self, explicit: Path | None = None):
        """Check canonical path safety; allow a new, not-yet-created workspace."""
        if explicit is None:
            cwd = Path.cwd()
            for candidate in (cwd, *cwd.parents):
                marker = candidate / METADATA_DIR / "settings.json"
                if (candidate / METADATA_DIR).is_symlink() or marker.is_symlink():
                    raise ValueError(f"unsafe workspace marker: {marker}")
                if marker.exists():
                    if not marker.is_file():
                        raise ValueError(f"invalid workspace marker: {marker}")
                    explicit = candidate
                    break
            if explicit is None:
                value = os.environ.get(WORKSPACE_ENV)
                if not value:
                    raise FileNotFoundError("no workspace; enter a configured workspace or pass --ws PATH")
                explicit = Path(value).expanduser()
                if not explicit.is_absolute():
                    raise ValueError("FLEXSOC_WS must be an absolute workspace path")
        run = Path(explicit).expanduser()
        if (any(path.is_symlink() for path in (run.absolute(), *run.absolute().parents))
                or any((run / name).is_symlink()
                       for name in (METADATA_DIR, HISTORICAL_METADATA_DIR))):
            raise ValueError(f"unsafe run directory: {run}")
        if (run / METADATA_DIR).exists() and (run / HISTORICAL_METADATA_DIR).exists():
            raise ValueError(f"ambiguous workspace metadata: {run}")
        object.__setattr__(self, "root", run.resolve())

    @property
    def metadata(self) -> Path:
        """Use .fx for new workspaces and retain existing historical paths."""
        historical = self.root / HISTORICAL_METADATA_DIR
        return historical if historical.exists() else self.root / METADATA_DIR


def repository_root(explicit: Path | None = None) -> Path:
    """Find the enclosing FlexSoC checkout, preserving explicit/custom roots."""
    if explicit is not None:
        return Path(explicit).expanduser().resolve()
    cwd = Path.cwd()
    for candidate in (cwd, *cwd.parents):
        if ((candidate / "pyproject.toml").is_file()
                and (candidate / "src/flexsoc/__init__.py").is_file()
                and (candidate / "hw").is_dir()):
            return candidate
    # A custom or installed environment may deliberately use a different root.
    return cwd


class RuntimeSettings:
    """Own operational preferences, separately from authored hardware intent."""

    def __init__(self, run: Path | None):
        """Bind an explicit workspace, or an unconfigured read-only context."""
        self.run = Workspace(run).root if run is not None else None

    def read(self) -> dict:
        """Read workspace-local preferences without changing them."""
        if self.run is None:
            return {}
        path = Workspace(self.run).metadata / "cli_settings.json"
        if path.is_symlink():
            raise ValueError(f"unsafe CLI settings: {path}")
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or any(not isinstance(value, dict) for value in data.values()):
                raise ValueError("expected a mapping of scopes")
            return data
        except (OSError, ValueError) as exc:
            raise ValueError(f"invalid CLI settings: {exc}") from exc

    def update(self, change: Callable[[dict], None]) -> dict:
        """Merge explicit preference changes under the workspace-local lock."""
        if self.run is None:
            raise ValueError("runtime settings require an explicit workspace")
        directory = Workspace(self.run).metadata
        if directory.is_symlink():
            raise ValueError(f"unsafe CLI settings directory: {directory}")
        lock = directory / "cli_settings.lock"
        fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            data = self.read()
            before = json.dumps(data, sort_keys=True)
            change(data)
            if json.dumps(data, sort_keys=True) != before:
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, delete=False) as target:
                    temp = Path(target.name)
                    json.dump(data, target, indent=2, sort_keys=True)
                    target.write("\n")
                try:
                    os.replace(temp, directory / "cli_settings.json")
                finally:
                    temp.unlink(missing_ok=True)
            return data


# Authored configuration and hardware intent.

def direct_target(values: Mapping[str, object]) -> bool:
    """An explicitly named authored module can be the elaboration top itself."""
    core = values.get("rtl_core")
    return isinstance(core, dict) and isinstance(core.get("module"), str) and core["module"] == values.get("name")


def rtl_core_selection(values: Mapping[str, object]) -> tuple[str, str]:
    """Return the authored core path (relative to design/rtl/core) and module.

    An omitted selection uses the conventional scaffold name. Explicit
    selections are validated independently of the filesystem and may use a
    filename different from the module identifier.
    """
    name = values.get("name")
    if "rtl_core" not in values:
        return f"{name}_core.sv", f"{name}_core"
    selection = values["rtl_core"]
    if not isinstance(selection, dict) or set(selection) != {"file", "module"}:
        raise ValueError("rtl_core requires exactly file and module")
    file, module = selection["file"], selection["module"]
    if not isinstance(file, str) or not file or "\\" in file or any(ord(c) < 32 for c in file):
        raise ValueError("rtl_core.file must be a relative .sv path under design/rtl/core")
    path = PurePosixPath(file)
    if (path.is_absolute() or path.as_posix() != file or path.suffix != ".sv"
            or any(part in {".", "..", ".git"} for part in path.parts)):
        raise ValueError("rtl_core.file must be a relative .sv path under design/rtl/core")
    if not isinstance(module, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", module):
        raise ValueError("rtl_core.module must be a SystemVerilog identifier")
    if module == name and (values.get("kind", "ip") != "ip" or values.get("csr_banks") != {}):
        raise ValueError("a direct authored top requires an IP workspace and explicit csr_banks: {}")
    return file, module


class Configuration:
    """Own the authored configuration document and its validation rules."""

    def __init__(self, run_dir: Path | None = None):
        """Locate the selected document without reading or writing it."""
        self.workspace = Workspace(run_dir)
        self.run_dir = self.workspace.root
        self.metadata = self.workspace.metadata
        self.path = self.metadata / "settings.json"

    def read(self) -> dict[str, object]:
        """Read and check the authored JSON document without filling defaults."""
        if self.metadata.is_symlink() or self.path.is_symlink() or not self.path.is_file():
            raise FileNotFoundError(f"run configuration not found: {self.path}")
        values = json.loads(self.path.read_text(encoding="utf-8"))
        self.check(values)
        return values

    def check(self, values: object) -> None:
        """Enforce the small first-stage schema without RTL policy checks."""
        if not isinstance(values, dict) or set(values) - {"name", "version", "kind", "clock_domains", "sdc_defaults", "clock_relationships", "reset_groups", "input_clock_domains", "verification_interfaces", "csr_banks", "functional_ports", "rtl_core"}:
            raise ValueError("settings.json contains unsupported fields")
        if (not isinstance(values.get("name"), str) or
                not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*", values["name"])):
            raise ValueError("invalid or missing IP name")
        if "version" in values and (not isinstance(values["version"], str) or
                                    not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]*", values["version"])):
            raise ValueError("invalid IP version")
        if values.get("kind", "ip") not in ("ip", "soc"):
            raise ValueError("project kind must be ip or soc")
        if "rtl_core" in values:
            rtl_core_selection(values)
        if direct_target(values) and "clock_domains" not in values:
            raise ValueError("direct authored top requires explicit clock_domains (possibly empty)")
        if "clock_domains" in values:
            domains = values["clock_domains"]
            if not isinstance(domains, list) or (not domains and not direct_target(values)):
                raise ValueError("clock_domains must be a nonempty list except for a direct authored top")
            seen_domains: set[str] = set()
            seen_clocks: set[str] = set()
            seen_resets: dict[str, str] = {}
            identifier = r"[A-Za-z_][A-Za-z0-9_$]*"
            for domain in domains:
                if not isinstance(domain, dict) or set(domain) - {
                        "name", "clock", "reset", "reset_polarity", "period_ns"}:
                    raise ValueError("invalid clock domain fields")
                name, clock = domain.get("name"), domain.get("clock")
                if not isinstance(name, str) or not re.fullmatch(identifier, name):
                    raise ValueError("invalid clock domain name")
                if not isinstance(clock, str) or not re.fullmatch(identifier, clock):
                    raise ValueError("invalid clock port")
                if name in seen_domains or clock in seen_clocks:
                    raise ValueError("duplicate clock domain or clock port")
                if "period_ns" in domain:
                    self.check_timing_value("period_ns", domain["period_ns"], positive=True)
                seen_domains.add(name)
                seen_clocks.add(clock)
                reset = domain.get("reset")
                polarity = domain.get("reset_polarity")
                if reset is None:
                    if "reset_polarity" in domain:
                        raise ValueError("reset polarity requires a reset port")
                else:
                    if not isinstance(reset, str) or not re.fullmatch(identifier, reset):
                        raise ValueError("invalid reset port")
                    if reset == clock or polarity not in {"active_low", "active_high"}:
                        raise ValueError("invalid reset port or polarity")
                    if reset in seen_resets and seen_resets[reset] != polarity:
                        raise ValueError("conflicting reset polarity")
                    seen_resets[reset] = polarity

        if "csr_banks" in values:
            banks = values["csr_banks"]
            domains = {item["name"]: item for item in values.get("clock_domains", ())}
            if not isinstance(banks, dict):
                raise ValueError("csr_banks must be a mapping")
            identifier = r"[A-Za-z_]\w*"
            blocks, prefixes, pins = set(), set(), set()
            for name, bank in banks.items():
                if (not re.fullmatch(identifier, name) or not isinstance(bank, dict)
                        or set(bank) != {"block", "domain", "reg2hw", "hw2reg", "prefix"}):
                    raise ValueError(f"invalid CSR bank: {name}")
                for key in ("block", "reg2hw", "hw2reg", "prefix", "domain"):
                    if not isinstance(bank[key], str) or not (re.fullmatch(identifier, bank[key])
                            or key == "prefix" and bank[key] == ""):
                        raise ValueError(f"invalid CSR bank {name} {key}")
                if bank["domain"] not in domains or not domains[bank["domain"]].get("reset"):
                    raise ValueError(f"CSR bank {name} requires a configured clock/reset domain")
                if (bank["block"] in blocks or bank["prefix"] in prefixes
                        or bank["reg2hw"] == bank["hw2reg"]
                        or {bank["reg2hw"], bank["hw2reg"]} & pins):
                    raise ValueError(f"duplicate CSR bank binding: {name}")
                blocks.add(bank["block"])
                prefixes.add(bank["prefix"])
                pins.update((bank["reg2hw"], bank["hw2reg"]))

        if "functional_ports" in values:
            ports = values["functional_ports"]
            if not isinstance(ports, dict):
                raise ValueError("functional_ports must be a mapping")
            reserved = {signal for item in values.get("clock_domains", ())
                        for signal in (item["clock"], item.get("reset")) if signal}
            reserved.update(bank[key] for bank in values.get("csr_banks", {}).values()
                            for key in ("reg2hw", "hw2reg"))
            for name, port in ports.items():
                if (not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) or name in reserved
                        or not isinstance(port, dict) or set(port) - {"direction", "width", "signed"}
                        or port.get("direction") not in {"input", "output"}
                        or type(port.get("width")) is not int or port["width"] < 1
                        or type(port.get("signed", False)) is not bool):
                    raise ValueError(f"invalid functional port: {name}")

        if "verification_interfaces" in values:
            interfaces = values["verification_interfaces"]
            if not isinstance(interfaces, dict):
                raise ValueError("verification_interfaces must be a mapping")
            identifier = r"[A-Za-z_][A-Za-z0-9_]*"
            for name, binding in interfaces.items():
                if (not re.fullmatch(identifier, name) or not isinstance(binding, dict)
                        or set(binding) - {"clock", "direction", "valid", "ready", "fields", "period_ns"}
                        or binding.get("direction") not in {"input", "output"}):
                    raise ValueError(f"invalid verification interface: {name}")
                raw_pins = direct_target(values) and "valid" not in binding
                if direct_target(values) and values.get("clock_domains") == [] and not raw_pins:
                    raise ValueError(f"{name}: clockless interfaces must be direct pins")
                if raw_pins and ("ready" in binding or "period_ns" in binding):
                    raise ValueError(f"{name}: direct pins have no handshake or independent clock period")
                if raw_pins and binding.get("clock") not in (
                        None, *(domain["clock"] for domain in values.get("clock_domains", ()))):
                    raise ValueError(f"{name}: direct pins require a configured clock or explicit clockless timing")
                if raw_pins and values.get("clock_domains") != [] and not binding.get("clock"):
                    raise ValueError(f"{name}: clocked direct pins require a clock")
                for key in ("clock", "valid", "ready"):
                    if (key == "ready" or raw_pins and key in {"clock", "valid"}) and binding.get(key) is None:
                        continue
                    if not isinstance(binding.get(key), str) or not re.fullmatch(identifier, binding[key]):
                        raise ValueError(f"invalid {name} {key} binding")
                fields = binding.get("fields")
                if (not isinstance(fields, dict) or not fields or
                        any(not re.fullmatch(identifier, field) or not isinstance(pin, str)
                            or not re.fullmatch(identifier, pin) for field, pin in fields.items())):
                    raise ValueError(f"invalid {name} payload binding")
                pins = [*fields.values()]
                if not raw_pins:
                    pins.append(binding["valid"])
                if binding.get("ready"):
                    pins.append(binding["ready"])
                if len(set(pins)) != len(pins) or binding.get("clock") in pins:
                    raise ValueError(f"duplicate signals in {name} binding")
                if "period_ns" in binding:
                    self.check_timing_value("period_ns", binding["period_ns"], positive=True)

        if "clock_relationships" in values:
            relationships = values["clock_relationships"]
            if not isinstance(relationships, list):
                raise ValueError("clock_relationships must be a list")
            seen_pairs: set[frozenset[str]] = set()
            known_clocks = {domain["clock"] for domain in values.get("clock_domains", [])}
            for relation in relationships:
                if (not isinstance(relation, dict) or set(relation) != {"clocks", "relation"}
                        or not isinstance(relation["relation"], str)
                        or relation["relation"] not in {"synchronous", "asynchronous"}):
                    raise ValueError("invalid clock relationship")
                clocks = relation["clocks"]
                if (not isinstance(clocks, list) or len(clocks) != 2
                        or any(not isinstance(clock, str) or clock not in known_clocks
                               for clock in clocks) or clocks[0] == clocks[1]):
                    raise ValueError("invalid clock relationship clocks")
                pair = frozenset(clocks)
                if pair in seen_pairs:
                    raise ValueError("duplicate clock relationship")
                seen_pairs.add(pair)

        if "reset_groups" in values:
            # A group is an external reset-epoch contract, not electrical
            # equivalence or a waiver of RDC checks.
            groups = values["reset_groups"]
            known = {domain.get("reset") for domain in values.get("clock_domains", ())} - {None}
            seen = set()
            if not isinstance(groups, list):
                raise ValueError("reset_groups must be a list")
            for group in groups:
                if (not isinstance(group, list) or len(group) < 2
                        or any(not isinstance(reset, str) or reset not in known for reset in group)
                        or len(set(group)) != len(group) or seen.intersection(group)):
                    raise ValueError("invalid or overlapping reset group")
                seen.update(group)

        if "input_clock_domains" in values:
            associations = values["input_clock_domains"]
            clocks = {domain["clock"] for domain in values.get("clock_domains", ())}
            events = clocks | {domain.get("reset") for domain in values.get("clock_domains", ())}
            if (not isinstance(associations, dict)
                    or any(not isinstance(pin, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", pin) or pin in events
                           or not isinstance(clock, str) or clock not in clocks
                           for pin, clock in associations.items())):
                raise ValueError("invalid input_clock_domains association")

        if "sdc_defaults" in values:
            defaults = values["sdc_defaults"]
            allowed = {"clock_period_ns", "input_delay_ns", "output_delay_ns",
                       "input_transition_ns", "output_load", "clock_uncertainty_ratio"}
            if not isinstance(defaults, dict) or set(defaults) - allowed:
                raise ValueError("invalid sdc_defaults fields")
            for key, value in defaults.items():
                self.check_timing_value(key, value, positive=key == "clock_period_ns")
                if key == "clock_uncertainty_ratio" and value >= 1:
                    raise ValueError("clock_uncertainty_ratio must be smaller than 1")

    def check_timing_value(self, name: str, value: object, *, positive: bool) -> None:
        """Require finite numeric SDC settings; reject booleans and negative values."""
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or not math.isfinite(value) or value < 0 or (positive and value == 0)):
            raise ValueError(f"invalid SDC timing value: {name}")

    def write(self, values: Mapping[str, object]) -> None:
        """Publish settings atomically without accepting their fingerprint."""
        if self.metadata.is_symlink() or self.path.is_symlink():
            raise ValueError(f"unsafe config path: {self.path}")
        self.metadata.mkdir(parents=True, exist_ok=True)
        self.atomic_write(self.path, json.dumps(values, indent=2, sort_keys=True) + "\n")

    def atomic_write(self, destination: Path, content: str) -> None:
        """Replace one file atomically in its already checked directory."""
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=destination.parent,
                                         prefix=".flexsoc-", delete=False) as stream:
            temp = Path(stream.name)
            stream.write(content)
        try:
            os.replace(temp, destination)
        finally:
            temp.unlink(missing_ok=True)


# Public Config operation. Evidence is resolved only at the Task boundary.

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
            from flexsoc.tasks.core.evidence.store import EvidenceStore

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
            allowed = {"itf": {"all", "reg_iface", "tlul", "axi_lite", "axi", "direct"},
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
        from flexsoc.tasks.core.evidence.store import EvidenceStore

        evidence = EvidenceStore(self.run_dir)
        entry = evidence.inspect_one("config")
        accepted = entry.inputs.get(self.path.relative_to(self.run_dir).as_posix()) if entry.integrity == "VERIFIED" else None
        freshness = "NOT_RUN" if entry.state == "MISSING" else entry.freshness
        integrity = entry.integrity
        return ConfigResult(status, changed, self.run_dir, self.path, saved,
                            {"version": "0.1.0", "kind": "ip", **saved}, freshness, integrity,
                            evidence.sha256(self.path), accepted, runtime)
