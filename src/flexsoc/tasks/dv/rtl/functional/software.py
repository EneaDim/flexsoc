"""Export only the authored, ordered CSR configuration to portable C."""
from __future__ import annotations

import re
import sys
from types import ModuleType

from flexsoc.tasks.core.evidence.store import EvidenceStore, evidence_state
from .contract import RTLTestsResult
from .scenario import Scenario, load_scenario
from .verification import RTLVerification


_FULL = 0xFFFF_FFFF


def render_configuration(function: str, scenario: Scenario, regmap, banks: dict[str, str]) -> tuple[str, str]:
    """Use generated register metadata and the existing per-bank MMIO drivers.

    Return a header and source. No simulation, Python sequence translation, or
    conversion of simulated bus cycles into software time is performed.
    """
    if not scenario.csr_config:
        raise ValueError("scenario has no static csr_config to export")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", function):
        raise ValueError("invalid C configuration function name")
    used: dict[str, str] = {}
    statements = []
    polls = False
    for index, op in enumerate(scenario.csr_config, 1):
        domain, _, name = op.name.rpartition(".")
        domain = domain or regmap.PRIMARY_DOMAIN
        block = banks.get(domain)
        if block is None or any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", s) for s in (domain, block)):
            raise ValueError(f"unknown or invalid CSR bank: {domain}")
        try:
            register = regmap.domain(domain).reg(name)
        except KeyError as exc:
            raise ValueError(f"unknown CSR register: {op.name}") from exc
        if not 0 <= register.offset <= _FULL or register.offset % 4:
            raise ValueError(f"{op.name}: requires aligned 32-bit MMIO offset")
        mask = _FULL if op.mask is None else op.mask
        if not 0 <= op.value <= _FULL or not 0 <= mask <= _FULL:
            raise ValueError(f"{op.name}: C export requires 32-bit value and mask")
        used[domain] = block
        device = f"bank_{domain}"
        offset = f"UINT32_C(0x{register.offset:08x})"
        value = f"UINT32_C(0x{op.value:08x})"
        statements.append(f"    /* {index}: {op.kind} {register.path} */")
        if op.kind == "write":
            if not register.writable:
                raise ValueError(f"{op.name}: not writable")
            if mask != _FULL:
                raise ValueError(f"{op.name}: masked writes require authored software; cannot export RMW")
            statements.append(f"    {block}_write32({device}, {offset}, {value});")
        else:
            if not register.readable:
                raise ValueError(f"{op.name}: not readable")
            condition = (f"({block}_read32({device}, {offset}) & UINT32_C(0x{mask:08x}))"
                         f" == UINT32_C(0x{op.value & mask:08x})")
            if op.kind == "expect":
                statements.append(f"    if (!({condition})) return -{index};")
            else:
                polls = True
                statements += [f"    /* RTL timeout: {op.timeout_cycles} bus cycles; not a software time bound. */",
                               "    for (uint32_t remaining = poll_reads; ; --remaining) {",
                               f"        if (remaining == 0u) return -{index};",
                               f"        if ({condition}) break;", "    }"]
    arguments = [f"const {block}_device_t *bank_{domain}" for domain, block in used.items()]
    if polls:
        arguments.append("uint32_t poll_reads")
    declaration = f"int {function}(\n    " + ",\n    ".join(arguments) + "\n)"
    guard = f"FLEXSOC_{function.upper()}_H"
    header = ["/* Generated static CSR configuration; do not edit. */", f"#ifndef {guard}", f"#define {guard}",
              "#include <stdint.h>", *[f'#include "{block}.h"' for block in dict.fromkeys(used.values())], "",
              "/* Caller owns reset, clocks, device mapping, MMIO ordering and side effects.",
              " * Return 0 on success, or minus the failing operation's 1-based index.",
              " * Each poll, if present, is bounded by poll_reads MMIO reads, not time.",
              " * Functional stimulus and RTL parameter programming are not exported. */",
              declaration + ";", "", f"#endif /* {guard} */", ""]
    source = [f'#include "{function}.h"', "", declaration, "{", *statements, "    return 0;", "}", ""]
    return "\n".join(header), "\n".join(source)


def export_configuration(verification: RTLVerification) -> RTLTestsResult:
    """Consume accepted scenario and current CSR collateral, then seal generated C."""
    req = verification.request
    if not req.test or req.interface != "all" or req.seed < 0:
        raise ValueError("--export-c requires --test and a nonnegative seed, without --itf")
    if not verification.has_csr():
        raise ValueError("C configuration export requires CSR banks")
    store = EvidenceStore(verification.run_dir)
    inputs = {}
    stages = (("dv/rtl/functional/scenario/" + req.test, "ACCEPTED", "fx rtest --validate"),
              ("design/rtl/csr/py", "RECORDED", "fx csr --py"),
              ("design/rtl/csr/sw", "RECORDED", "fx csr --sw"))
    entries = []
    for stage, state, command in stages:
        entry = store.inspect_one(stage)
        if (entry.state, entry.freshness, entry.integrity) != (state, "CLEAN", "VERIFIED"):
            raise ValueError(f"{stage} is not current; run {command}")
        entries.append(entry)
        inputs.update({key: store.checked_file(key) for key in (*entry.inputs, *entry.outputs)})
        inputs.update(verification.inputs(entry.record, entry.record.with_suffix(".sha256")))
    accepted, py, sw = entries
    regmap_key = verification.regmap.relative_to(store.run_dir).as_posix()
    if regmap_key not in py.outputs:
        raise ValueError("CSR Python map is not recorded")
    before = store.fingerprint(inputs)
    scenario = load_scenario(verification.scenarios, req.test, seed=req.seed)
    if scenario.seed != req.seed:
        raise ValueError("scenario did not preserve the requested export seed")
    scenario.validate(interfaces=verification.config.get("verification_interfaces", {}))
    if not verification.inputs(*scenario.vector_dependencies).keys() <= accepted.inputs.keys():
        raise ValueError("Model vector provenance not accepted; run fx rtest --validate")
    # Execute only the current generated metadata module, without a stale bytecode cache.
    module = ModuleType("_flexsoc_configuration_regmap")
    previous = sys.modules.get(module.__name__)
    sys.modules[module.__name__] = module
    try:
        exec(compile(verification.regmap.read_bytes(), str(verification.regmap), "exec"), module.__dict__)
    finally:
        if previous is None:
            sys.modules.pop(module.__name__, None)
        else:
            sys.modules[module.__name__] = previous
    bindings = verification.config.get("csr_banks")
    banks = ({name: data["block"] for name, data in bindings.items()} if bindings is not None
             else {module.PRIMARY_DOMAIN: verification.top})
    if module.TOP != verification.top or set(banks) != set(module.DOMAINS):
        raise ValueError("CSR map does not match configured banks")
    for block in banks.values():
        for suffix in (".h", ".c", "_regs.h"):
            if f"design/rtl/csr/sw/{block}{suffix}" not in sw.outputs:
                raise ValueError(f"CSR C driver is not recorded for {block}; run fx csr --sw")
    function = f"{verification.top}_{req.test}_{req.seed}_configure"
    header, source = render_configuration(function, scenario, module, banks)
    stage = f"dv/rtl/functional/software/{req.test}-{req.seed}"
    files = {f"dv/rtl/functional/software/{function}{suffix}": text.encode("utf-8")
             for suffix, text in ((".h", header), (".c", source))}
    outputs = {name: store.checked_file(name) for name in files}
    prior = store.inspect_one(stage)
    if prior.state != "MISSING" and (prior.state != "RECORDED" or prior.integrity != "VERIFIED"
                                    or set(prior.outputs) != set(outputs)):
        raise ValueError("previous C export has invalid Evidence; preserve authored files and inspect")
    for name, path in outputs.items():
        if path.exists() and (name not in prior.outputs or store.sha256(path) != prior.outputs[name]):
            raise ValueError(f"refusing to overwrite unrecorded or edited C output: {path}")
    if store.fingerprint(inputs) != before:
        raise ValueError("C configuration inputs changed during export")
    for name, path in outputs.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        store.write(path, files[name])
    if store.fingerprint(inputs) != before:
        raise ValueError("C configuration inputs changed during export")
    entry = store.publish("record", stage, inputs, outputs)
    return RTLTestsResult(verification.top, req.action, "all", "c", verification.root,
                          tuple(outputs.values()), status="GENERATED", test=req.test,
                          reason="Static CSR configuration only; software execution not verified",
                          evidence_state=evidence_state(entry.freshness, entry.integrity),
                          freshness=entry.freshness, integrity=entry.integrity)
