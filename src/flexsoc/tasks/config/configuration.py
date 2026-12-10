"""Own the minimal authored configuration of one independently selected run."""

from __future__ import annotations

import json
import math
import os
import re
import tempfile
from pathlib import Path, PurePosixPath
from typing import Mapping

from flexsoc.tasks.config.context import Workspace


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
    if (not isinstance(module, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", module)
            or module == name):
        raise ValueError("rtl_core.module must be an identifier different from the generated top name")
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
        if "clock_domains" in values:
            domains = values["clock_domains"]
            if not isinstance(domains, list) or not domains:
                raise ValueError("clock_domains must be a nonempty list")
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
                for key in ("clock", "valid", "ready"):
                    if key == "ready" and binding.get(key) is None:
                        continue
                    if not isinstance(binding.get(key), str) or not re.fullmatch(identifier, binding[key]):
                        raise ValueError(f"invalid {name} {key} binding")
                fields = binding.get("fields")
                if (not isinstance(fields, dict) or not fields or
                        any(not re.fullmatch(identifier, field) or not isinstance(pin, str)
                            or not re.fullmatch(identifier, pin) for field, pin in fields.items())):
                    raise ValueError(f"invalid {name} payload binding")
                pins = [binding["valid"], *fields.values()]
                if binding.get("ready"):
                    pins.append(binding["ready"])
                if len(set(pins)) != len(pins) or binding["clock"] in pins:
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
