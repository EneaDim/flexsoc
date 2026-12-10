"""Authored formal configuration and RegGen-derived legal CSR transactions."""
from __future__ import annotations

import importlib
import json
import re
import sys
from pathlib import Path

DEFAULTS = {"schema_version": 1, "depth": 32, "timeout_s": 120,
            "response_cycles": 12, "ip_top": None, "ip_targets": {}}
SOURCE_DIRS = ("vip", "tb", "harness", "assumptions", "cover")
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


def read_config(path: Path) -> dict:
    """Reject unknown settings and nonpositive or ambiguous budgets."""
    value = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(value, dict) or not set(DEFAULTS) - {"ip_targets"} <= set(value) <= set(DEFAULTS)
            or type(value["schema_version"]) is not int or value["schema_version"] != 1):
        raise ValueError("invalid formal.json schema")
    for key in ("depth", "timeout_s", "response_cycles"):
        if type(value[key]) is not int or value[key] < 1:
            raise ValueError(f"{key} must be a positive integer")
    if value["ip_top"] is not None and (not isinstance(value["ip_top"], str)
                                         or not IDENT.fullmatch(value["ip_top"])):
        raise ValueError("invalid ip_top")
    value = {**DEFAULTS, **value}
    groups = value["ip_targets"]
    if not isinstance(groups, dict):
        raise ValueError("ip_targets must be an object")
    if groups:
        available = {source.relative_to(path.parent).as_posix() for source in sources(path.parent)}
        allocated = set()
        for name, group in groups.items():
            if not IDENT.fullmatch(name) or not name.startswith("ip_") or name == "ip_":
                raise ValueError(f"invalid authored IP target: {name}")
            if (not isinstance(group, dict) or "sources" not in group or
                    set(group) - {"sources", "depth", "cover_depth", "timeout_s"}):
                raise ValueError(f"invalid IP target contract: {name}")
            selected = group["sources"]
            if (not isinstance(selected, list) or not selected or
                    not all(isinstance(item, str) and item in available for item in selected) or
                    len(set(selected)) != len(selected) or not any(item.endswith(".sv") for item in selected)):
                raise ValueError(f"invalid IP target source set: {name}")
            for key in ("depth", "cover_depth", "timeout_s"):
                if key in group and (type(group[key]) is not int or group[key] < 1):
                    raise ValueError(f"{name}.{key} must be a positive integer")
            allocated.update(selected)
        if allocated != available:
            raise ValueError("unallocated authored FORMAL sources: " + ", ".join(sorted(available - allocated)))
    return value


def sources(folder: Path) -> tuple[Path, ...]:
    """Find only authored formal sources, ordered so checker precedes bind."""
    paths = []
    for name in SOURCE_DIRS:
        directory = folder / name
        if directory.is_symlink():
            raise ValueError(f"unsafe formal directory: {directory}")
        for path in sorted(directory.rglob("*")):
            if path.is_symlink():
                raise ValueError(f"unsafe formal source: {path}")
            if path.is_file() and path.suffix in (".sv", ".svh"):
                paths.append(path)
    return tuple(paths)


def reset_value(value: int | None, width: int) -> int | None:
    """Normalize RegGen's bool/int reset representation to an unsigned bit value."""
    if value is None:
        return None
    if type(value) not in (int, bool) or width < 1 or not 0 <= value < (1 << width):
        raise ValueError(f"CSR reset value {value!r} does not fit {width} bits")
    return int(value)


def csr_metadata(project: Path, source: Path) -> tuple[dict, tuple[Path, ...]]:
    """Read the independent CSR contract using the pinned RegGen model."""
    vendor = project / "vendor/opentitan_reggen/util"
    sys.path.insert(0, str(vendor))
    try:
        parser = importlib.import_module("reggen.ip_block")
        if Path(parser.__file__).resolve() != (vendor / "reggen/ip_block.py").resolve():
            raise ValueError("RegGen parser does not belong to selected repository")
        block = parser.IpBlock.from_path(str(source), [])
        get_basename = importlib.import_module("reggen.lib").get_basename
        dependencies = tuple(sorted({Path(module.__file__).resolve() for module in list(sys.modules.values())
            if getattr(module, "__file__", None) and Path(module.__file__).resolve().is_relative_to(vendor)}))
    finally:
        sys.path.remove(str(vendor))
    if len(block.reg_blocks) != 1 or block.regwidth != 32:
        raise ValueError(f"unsupported CSR configuration: {source}; expected one 32-bit block")
    bank = next(iter(block.reg_blocks.values()))
    if bank.windows:
        raise ValueError(f"CSR windows require a separate formal contract: {source}")
    if bank.async_if or any(reg.async_clk is not None or reg.sync_clk is not None for reg in bank.flat_regs):
        raise ValueError(f"clock-crossing CSR registers require a separate formal contract: {source}")
    registers, operations = [], []
    # Match the generated RegGen field-instance and hardware-structure naming
    # contract. Flattened offsets and access semantics come from HJSON, not RTL.
    paths = {}
    for item in bank.all_regs:
        concrete = getattr(item, "cregs", None)
        base = item.pregs[0].name.lower() if concrete is not None else item.name.lower()
        homogeneous = concrete is not None and item.is_homogeneous()
        field_index = 0
        for index, reg in enumerate(concrete if concrete is not None else [item]):
            for field in reg.fields:
                prefix = base if concrete is None else f"{base}[{field_index if homogeneous else index}]"
                field_name = field.name.lower()
                if len(reg.fields) != 1 and not homogeneous:
                    prefix += "." + (get_basename(field_name) if concrete is not None else field_name)
                paths[(reg.name, field.name)] = prefix
                field_index += 1
    field_ids = set()
    for index, reg in enumerate(bank.flat_regs):
        if reg.shadowed or reg.regwen or reg.writes_ignore_errors or (reg.hwre and not reg.hwext):
            raise ValueError(f"unsupported automatic CSR formal policy: {source}:{reg.name}")
        # RegGen registers the aggregate QE for internal storage when at least
        # one field has a software write-enable. Pure read-only/RC aggregates
        # have a different contract and are not accepted by this checker.
        if not reg.hwext and reg.needs_qe() and not reg.needs_we():
            raise ValueError(f"unsupported registered hardware strobe without software writes: {source}:{reg.name}")
        fields = []
        for field in reg.fields:
            sw = field.swaccess.key
            hw_read, hw_write = field.hwaccess.allows_read(), field.hwaccess.allows_write()
            if field.mubi or sw not in ("rw", "ro", "wo", "rw1c", "r0w1c", "rw1s", "rw0c", "rc", "none"):
                raise ValueError(f"unsupported automatic CSR field policy: {source}:{reg.name}.{field.name}")
            if reg.hwext and sw not in ("rw", "ro", "wo", "none"):
                raise ValueError(f"external storage side effects require an authored proof: {source}:{reg.name}.{field.name}")
            name = reg.name.lower() + ("_" + field.name.lower() if len(reg.fields) != 1 else "")
            if not IDENT.fullmatch(name) or name in field_ids:
                raise ValueError(f"ambiguous generated CSR field identifier: {source}:{name}")
            field_ids.add(name)
            readable = field.swaccess.allows_read()
            writable = field.swaccess.allows_write()
            constant = not (reg.hwext or hw_read or hw_write or writable or sw == "rc") and readable
            if not (constant or reg.hwext or hw_read or hw_write or writable):
                raise ValueError(f"unsupported inaccessible CSR field: {source}:{reg.name}.{field.name}")
            if constant and field.resval is None:
                raise ValueError(f"constant CSR field has no specified reset value: {source}:{reg.name}.{field.name}")
            fields.append(dict(name=name, path=paths[(reg.name, field.name)],
                lsb=field.bits.lsb, msb=field.bits.msb, width=field.bits.width(),
                reset=reset_value(field.resval, field.bits.width()), sw=sw, readable=readable, writable=writable,
                hw_read=hw_read, hw_write=hw_write, hwqe=field.hwqe, hwre=reg.hwre,
                external=reg.hwext, constant=constant))
        registers.append(dict(index=index, offset=reg.offset, name=reg.name, fields=fields))
        for write, direction in ((0, "Read"), (1, "Write")):
            if any((field["writable"] and field["sw"] != "rc") if write else field["readable"] for field in fields):
                operations.append(dict(index=index, offset=reg.offset, write=write,
                                       name=f"{direction}_{reg.name}"))
    if not operations:
        raise ValueError(f"no legal CSR accesses in {source}")
    return (dict(register_count=len(registers), registers=registers, operations=operations),
            (*dependencies, project / "vendor/opentitan_reggen.lock.hjson"))
