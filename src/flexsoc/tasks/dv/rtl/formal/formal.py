"""Independent CSR-first formal lifecycle and run-local Evidence."""
from __future__ import annotations

import json
import re
import shutil
import shlex
import subprocess
import uuid
from dataclasses import dataclass, field, replace
from copy import deepcopy
from pathlib import Path

from flexsoc.tasks.config.context import Workspace
from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.config.configuration import Configuration
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.design.rtl.flist.flist import Filelist
from flexsoc.tasks.design.rtl.interfaces import IP_INTERFACES, RTL_INTERFACES
from flexsoc.tasks.design.rtl.flist.paths import SourcePaths
from flexsoc.templates.engine import templates
from .config import DEFAULTS, SOURCE_DIRS, csr_metadata, read_config, sources, IDENT
from .sby import digest, inventory, run_job, missing_declarations, SMT_ENGINE, PDR_ENGINE, COMMON_TOOLS, PDR_TOOLS, WITNESS_SOLVER

STAGE = "dv/rtl/formal"
MODES = ("bmc", "prove", "cover")


def proof_engine(interface: str, proof_scope: str, mode: str) -> str:
    """Use the validated PDR strategy only for single-clock AXI-Lite transport."""
    if interface == "axi_lite" and proof_scope == "bank_transport" and mode == "prove":
        return PDR_ENGINE
    return SMT_ENGINE


def same_snapshot(prove: dict, cover: dict) -> bool:
    """Compare the model and shared tools, not engine-specific executables."""
    return (bool(prove.get("harness_sha256")) and bool(prove.get("dependencies")) and
            all(prove.get(key) == cover.get(key) for key in
                ("dependencies", "harness_sha256", "top", "multiclock", "frontend", "proof_scope")) and
            all(name in prove.get("tools", {}) and name in cover.get("tools", {}) and
                prove["tools"][name] == cover["tools"][name] for name in COMMON_TOOLS))


@dataclass(frozen=True, slots=True)
class FormalRequest:
    """Select one operation and explicit proof scope and budgets."""
    project_root: Path
    workspace: Path
    action: str = "summary"
    interface: str = "all"
    scope: str = "csr"
    mode: str = "all"
    target: str | None = None
    depth: int | None = None
    timeout: int | None = None
    force: bool = False
    allow_unpinned: bool = False


@dataclass(frozen=True, slots=True)
class FormalResult:
    """Separate accepted inputs, operation outcomes and recorded attempts."""
    action: str
    workspace: Path
    accepted: str
    records: tuple[dict, ...]
    status: str
    counts: dict = field(default_factory=lambda: dict.fromkeys(
        ("PROVEN", "FAILED", "UNKNOWN", "TIMEOUT", "VACUOUS", "COVERED", "NOT_RUN"), 0))
    targets: tuple[dict, ...] = ()
    acceptance: str = "NOT_ELIGIBLE"

    def as_dict(self) -> dict:
        """Serialize the completed Task result without evaluating proof policy."""
        return {"schema": "flexsoc.formal.v2", "action": self.action,
                "workspace": str(self.workspace), "accepted": self.accepted,
                "status": self.status, "counts": dict(self.counts), "records": deepcopy(list(self.records)),
                "targets": deepcopy(list(self.targets)), "acceptance": self.acceptance,
                "qualification": "NOT_EVALUATED"}


def write_json(path: Path, data: dict) -> None:
    """Publish a domain-owned JSON document atomically."""
    temp = path.with_name(path.name + ".tmp")
    if path.is_symlink() or temp.is_symlink():
        raise ValueError(f"unsafe formal output: {path}")
    temp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temp.replace(path)


class FormalVerification:
    """Resolve proof plans and inspect native evidence without launching proofs."""

    def __init__(self, request: FormalRequest):
        """Locate the configured run without invoking any producer."""
        self.request = request
        self.project = request.project_root.resolve()
        if request.workspace.is_symlink():
            raise ValueError("unsafe formal workspace")
        self.workspace = request.workspace.resolve()
        self.folder = self.workspace / STAGE
        self.config = self.folder / "formal.json"
        self.settings_path = Workspace(self.workspace).metadata / "settings.json"
        self.settings = Configuration(self.workspace).read()
        if request.target is not None and not IDENT.fullmatch(request.target):
            raise ValueError("invalid formal target")
        if request.interface not in (*RTL_INTERFACES, "all") or request.scope not in ("csr", "ip", "all"):
            raise ValueError("unsupported formal interface or scope")
        if request.interface == "axi" and request.scope == "csr" and request.action == "run":
            raise ValueError("AXI Full supports authored formal targets, not generated CSR proofs")
        if request.mode not in (*MODES, "all") or any(v is not None and (type(v) is not int or v < 1)
                                                     for v in (request.depth, request.timeout)):
            raise ValueError("unsupported formal mode or budget")
        if request.allow_unpinned and request.action != "run":
            raise ValueError("--allow-unpinned is run-only")
        self.safe(self.folder)
        if not IDENT.fullmatch(str(self.settings["name"])):
            raise ValueError("formal requires a SystemVerilog-compatible IP name")

    def safe(self, path: Path) -> None:
        """Refuse writes through symbolic links outside the owned workspace."""
        if not path.is_relative_to(self.workspace) or any(p.is_symlink() for p in (path, *path.parents)
                                                         if p.is_relative_to(self.workspace)):
            raise ValueError(f"unsafe formal path: {path}")

    def local(self, paths) -> dict[str, Path]:
        """Supply only real workspace-local files to shared Evidence."""
        return {p.relative_to(self.workspace).as_posix(): p for p in paths if p.is_relative_to(self.workspace)}

    def authored(self) -> dict[str, Path]:
        """Collect explicit input inventory, independent of generated results."""
        return self.local((self.config, *sources(self.folder)))

    def evidence(self, stage: str):
        """Read one existing domain record without publication."""
        return EvidenceStore(self.workspace).inspect_one(stage)

    def accepted(self) -> str:
        """Detect modified, removed and newly authored sources since validation."""
        entry = self.evidence(STAGE + "/accepted")
        if entry.state != "ACCEPTED" or entry.integrity != "VERIFIED":
            return "MISSING" if entry.integrity == "MISSING" else "INVALID"
        return "CLEAN" if entry.freshness == "CLEAN" and set(entry.inputs) == set(self.authored()) else "STALE"

    @staticmethod
    def build_result(action, workspace, accepted, records, status, planned) -> FormalResult:
        """Compute proof and acceptance policy once from the selected recorded observations."""
        records = deepcopy(list(records))
        counts = dict.fromkeys(("PROVEN", "FAILED", "UNKNOWN", "TIMEOUT", "VACUOUS", "COVERED", "NOT_RUN"), 0)
        for record in records:
            for prop in record.get("properties", []):
                counts[prop["status"]] += 1
                if record["mode"] != "prove":
                    continue
                prop["vacuity_status"] = "NOT_CHECKED"
                if prop["status"] != "PROVEN":
                    continue
                cover = next((other for other in records if other["mode"] == "cover" and
                              all(other.get(key) == record.get(key) for key in
                                  ("interface", "target")) and
                              other.get("evidence") == record.get("evidence") == "CLEAN" and
                              same_snapshot(record, other)), None)
                if cover is None:
                    continue
                identity = prop.get("hierarchy", "")
                trigger = identity[:-2] + "_C" if identity.endswith("_A") else identity
                witnesses = [p for p in cover["properties"] if p.get("hierarchy", "") == trigger
                             and p.get("status") == "COVERED" and p.get("trace")] if trigger != identity else []
                prop["vacuity_status"] = "NON_VACUOUS" if witnesses else "UNKNOWN"
                if witnesses:
                    prop["vacuity_scope"] = "declared companion cover reachability only"
                    prop["vacuity_witness"] = witnesses[0].get("trace")
        targets = []
        planned = set(planned)
        for interface, target in sorted(planned | {(r["interface"], r["target"]) for r in records}):
            pair = {r["mode"]: r for r in records if r["interface"] == interface and r["target"] == target}
            prove, cover = pair.get("prove"), pair.get("cover")
            issues = []
            if not prove or not cover:
                issues.append("PROVE_OR_COVER_MISSING")
            elif not all(r.get("complete") and r.get("evidence") == "CLEAN" for r in (prove, cover)):
                issues.append("PROOF_OR_EVIDENCE_INCOMPLETE")
            elif not same_snapshot(prove, cover):
                issues.append("SNAPSHOT_MISMATCH")
            if prove and (target == "ip" or target.startswith("ip_")) and (not prove["properties"] or
                    any(p.get("vacuity_status") != "NON_VACUOUS" for p in prove["properties"])):
                issues.append("COMPANION_REACHABILITY_OPEN")
            proof_status = "COMPLETE" if not issues else "INCOMPLETE"
            if not all(r and r.get("toolchain_status") == "PINNED" and
                       r.get("execution_policy") == "PINNED_ONLY" and r.get("frontend") == "BUILTIN" and
                       r.get("proof_scope") in ("bank_transport", "register_core", "top_connection", "ip_top") and
                       r.get("engine") == proof_engine(interface, r["proof_scope"], r["mode"]) and
                       set(r.get("tools", {})) == (COMMON_TOOLS | (PDR_TOOLS if r.get("engine") == PDR_ENGINE else set())) and
                       (r.get("engine") != PDR_ENGINE or (not r.get("multiclock") and
                        all(r["tools"][name].get("version") and
                            r["tools"][name].get("version_returncode") == 0 for name in PDR_TOOLS)))
                       for r in (prove, cover)):
                issues.append("PINNED_PROVENANCE_REQUIRED")
            if accepted != "CLEAN":
                issues.append("AUTHORED_INPUTS_NOT_CURRENT")
            if (interface, target) not in planned:
                issues.append("NOT_IN_CURRENT_SELECTION")
            targets.append({"interface": interface, "target": target, "proof_status": proof_status,
                            "technical_eligibility": "NOT_ELIGIBLE" if issues else "ELIGIBLE", "issues": issues})
        eligible = bool(planned) and all(t["technical_eligibility"] == "ELIGIBLE" for t in targets
                                         if (t["interface"], t["target"]) in planned)
        return FormalResult(action, workspace, accepted, tuple(records), status, counts,
                            tuple(targets), "ELIGIBLE" if eligible else "NOT_ELIGIBLE")

    def inspect(self) -> list[dict]:
        """Read latest attempt per target/mode, including external dependencies."""
        records = []
        accepted = self.accepted()
        filelists = {}
        csr_record = None
        results = self.folder / "results"
        self.safe(results)
        planned = set(self.planned_targets())
        for path in sorted(results.glob("*/*/*/summary.json")):
            self.safe(path)
            itf, target, mode = path.relative_to(results).parts[:3]
            if (itf, target) not in planned or not self.selected(itf, target, mode):
                continue
            entry = self.evidence(f"{STAGE}/{itf}/{target}/{mode}")
            try:
                if entry.integrity != "VERIFIED" or entry.state != "RECORDED" or any(
                        name in entry.outputs for name in entry.changes):
                    raise ValueError("record or recorded artifacts failed Evidence verification")
                record = json.loads(path.read_text(encoding="utf-8"))
                if itf not in filelists:
                    filelists[itf] = Filelist(self.workspace, itf, project_root=self.project).inspect().status
                if target.startswith("csr_") and csr_record is None:
                    csr_record = self.evidence("design/rtl/csr/rtl")
                upstream_clean = filelists[itf] == "CLEAN" and (not target.startswith("csr_") or
                    (csr_record.state, csr_record.freshness, csr_record.integrity) == ("RECORDED", "CLEAN", "VERIFIED"))
                clean = (upstream_clean and entry.state == "RECORDED" and entry.integrity == "VERIFIED"
                         and entry.freshness == "CLEAN" and accepted == "CLEAN"
                         and record.get("evidence") == "CLEAN")
                # Use the actual top source to recover the proof's original
                # workspace. Preserve producer and tool fingerprints strictly.
                roots = self.dependency_paths(itf, record)
                producer_changed = False
                for name, sha in record["dependencies"].items():
                    path = roots.resolve(name)
                    if path == Path(__file__).resolve():
                        producer_changed = digest(path) != sha
                    elif not path.is_file() or digest(path) != sha:
                        clean = False
                        record.setdefault("freshness_diagnostic", f"missing or changed dependency: {name}")
                if clean and producer_changed:
                    # The producer's whole-file fingerprint records provenance.
                    # A different producer can reuse a proof only if its current
                    # technical plan exactly reproduces the sealed native job.
                    try:
                        self.verify_proof_plan(record, roots, entry.outputs)
                    except (OSError, ValueError, KeyError, ImportError) as exc:
                        clean = False
                        record["freshness_diagnostic"] = str(exc)
                for name, tool in record.get("tools", {}).items():
                    path = self.current_tool(name)
                    if path is None or not path.is_file() or digest(path) != tool["sha256"]:
                        clean = False
                        record.setdefault("freshness_diagnostic", f"missing or changed executable: {name}")
                damaged = entry.integrity != "VERIFIED" or any(name in entry.outputs for name in entry.changes)
                record["evidence"] = "CLEAN" if clean else "INVALID" if damaged else "STALE"
                if damaged:
                    # Do not publish untrusted property statuses from a modified result file.
                    record["properties"] = []
                    record["complete"] = False
            except (OSError, ValueError, KeyError, ImportError) as exc:
                record = {"interface": itf, "target": target, "mode": mode, "evidence": "INVALID",
                          "complete": False, "properties": [], "diagnostic": str(exc)}
            records.append(record)
        return records

    def dependency_paths(self, interface: str, record: dict) -> SourcePaths:
        """Resolve proof dependencies against the recorded source and repository roots."""
        dependencies = record["dependencies"]
        top = self.workspace / "design/rtl/interfaces" / interface / f"{self.settings['name']}.sv"
        return SourcePaths(self.workspace, self.project, top, dependencies, {})

    @staticmethod
    def current_tool(name: str) -> Path | None:
        """Resolve the actual selected executable, independent of historical location."""
        if name in PDR_TOOLS:
            yosys = shutil.which("yosys")
            return Path(yosys).resolve().with_name(name) if yosys else None
        path = shutil.which(name)
        return Path(path).resolve() if path else None

    def verify_proof_plan(self, record: dict, roots: SourcePaths, outputs: dict) -> None:
        """Reconstruct the native proof input without executing or resealing it."""
        request = replace(self.request, interface=record["interface"], target=record["target"],
                          mode=record["mode"], depth=record["requested_depth"], timeout=record["timeout_s"])
        verification = FormalVerification(request)
        plans = list(verification.proof_plans(read_config(self.config)))
        if len(plans) != 1:
            raise ValueError("recorded proof does not identify a current job")
        interface, target, scope, mode, top, generated, expected, authored, rtl, includes, deps, config, multiclock = plans[0]
        engine = proof_engine(interface, scope, mode)
        if (scope, top, multiclock, engine) != (record["proof_scope"], record["top"],
                                                record["multiclock"], record["engine"]):
            raise ValueError("recorded proof contract changed")
        recorded = {roots.resolve(name) for name in record["dependencies"]}
        if not set(deps) <= recorded:
            raise ValueError("current proof requires new dependencies")
        directory = roots.resolve(record["directory"])
        paths = {name: directory / name for name in ("formal.sv", "sources.f", "job.sby")}
        if any(path.relative_to(self.workspace).as_posix() not in outputs or
               digest(path) != outputs[path.relative_to(self.workspace).as_posix()] for path in paths.values()):
            raise ValueError("native proof plan is not sealed")
        if paths["formal.sv"].read_text(encoding="utf-8") != generated or digest(paths["formal.sv"]) != record["harness_sha256"]:
            raise ValueError("generated proof harness changed")
        native = []
        for line in paths["sources.f"].read_text(encoding="utf-8").splitlines():
            tokens = shlex.split(line)
            if len(tokens) == 2 and tokens[0] == "-I":
                native.append(("include", roots.resolve(tokens[1])))
            elif len(tokens) == 1:
                native.append(("source", roots.resolve(tokens[0])))
            else:
                raise ValueError("unsupported recorded native proof argument")
        if native != [("include", path) for path in includes] + [("source", path) for path in (*rtl, paths["formal.sv"])]:
            raise ValueError("native proof source order changed")
        job = templates.render("dv/rtl/formal/sby.sby.j2", top=top, mode=mode,
                               depth=record["requested_depth"], timeout=record["timeout_s"], multiclock=multiclock,
                               frontend=record["frontend"], engine=engine,
                               aigsmt=WITNESS_SOLVER if engine == PDR_ENGINE else None)
        if paths["job.sby"].read_text(encoding="utf-8") != job:
            raise ValueError("native proof script changed")
        observed = {p.get("authored_label") for p in record["properties"]}
        assumptions = {p.get("authored_label") for p in record["assumptions"]}
        kind = "COVER" if mode == "cover" else "ASSERT"
        if (not {name for name, value in expected.items() if value == kind} <= observed or
                not {name for name, value in expected.items() if value == "ASSUME"} <= assumptions):
            raise ValueError("recorded proof obligations changed")

    def selected(self, interface: str, target: str, mode: str) -> bool:
        """Apply the same selection to recorded and new proof attempts."""
        req = self.request
        return ((req.interface in ("all", interface)) and
                (req.scope == "all" or (req.scope == "ip") == (target == "ip" or target.startswith("ip_"))) and
                (req.target is None or req.target == target) and req.mode in ("all", mode))

    def csr_banks(self) -> dict:
        """Resolve explicit banks or the existing single-bank convention."""
        if self.settings.get("kind") == "soc":
            return {}
        banks = self.settings.get("csr_banks")
        if banks is not None:
            return banks
        domains = self.settings.get("clock_domains", [{"name": "main"}])
        hjson = self.workspace / "design/rtl/csr" / (self.settings["name"] + ".hjson")
        return ({domains[0]["name"]: {"block": self.settings["name"],
                 "domain": domains[0]["name"], "prefix": "", "reg2hw": "reg2hw",
                 "hw2reg": "hw2reg"}} if hjson.is_file() else {})

    def target_specs(self, rtl, formal_sources, banks, config) -> list[tuple[str, str | None, str]]:
        """List CSR and IP targets; do not execute or accept any other stage."""
        targets = [(name, bank["block"], kind) for label, bank in banks.items()
                   for name, kind in ((f"csr_core_{label}", "csr_core"), (f"csr_{label}", "csr_bank"))]
        if len({name for name, _, _ in targets}) != len(targets):
            raise ValueError("CSR bank names conflict with reserved formal target names")
        if banks:
            if "top" in banks:
                raise ValueError("CSR bank label top conflicts with reserved csr_top target")
            targets.append(("csr_top", None, "csr_top"))
        inline = self.request.scope != "csr" and any(
            source.is_relative_to(self.workspace / "design/rtl/core") and
            re.search(r"\b(?:assert|cover|assume)\b|`(?:ASSERT|ASSUME|COVER)\w*\s*\(",
                      re.sub(r"/\*.*?\*/|//[^\n]*", "", source.read_text(encoding="utf-8"), flags=re.S))
            for source in rtl)
        if config["ip_targets"]:
            targets.extend((name, None, "ip") for name in config["ip_targets"])
        elif formal_sources or inline or self.request.scope == "ip" or self.request.target == "ip":
            targets.append(("ip", None, "ip"))
        return targets

    def interfaces(self) -> tuple[str, ...]:
        """Select existing SoC tops or the published IP qualification interfaces."""
        if self.request.interface != "all":
            return (self.request.interface,)
        if self.settings.get("kind") == "soc":
            return tuple(bus for bus in RTL_INTERFACES if
                         (self.workspace / "design/rtl/interfaces" / bus / f"{self.settings['name']}.sv").is_file())
        return IP_INTERFACES

    def planned_targets(self) -> tuple[tuple[str, str], ...]:
        """Include unexecuted targets in acceptance views, without invoking a producer."""
        banks = self.csr_banks()
        formal_sources = sources(self.folder)
        config = read_config(self.config) if self.config.is_file() else DEFAULTS
        result = []
        for interface in self.interfaces():
            # Use authored core inventory if no filelist has been produced yet.
            # This can conservatively require an IP proof but cannot hide one.
            core = self.workspace / "design/rtl/core"
            rtl = (*core.rglob("*.sv"), *core.rglob("*.v"))
            for target, _, _ in self.target_specs(rtl, formal_sources, banks if interface in IP_INTERFACES else {}, config):
                if any(self.selected(interface, target, mode) for mode in MODES):
                    result.append((interface, target))
        return tuple(sorted(result))

    def reset_environment(self, domains: list[dict]) -> list[list[dict]]:
        """Group startup reset contracts using configured reset epochs.

        Each reset stays asserted until every associated clock has sampled
        reset once. Independent reset epochs remain independent; repeated
        resets require an authored environment.
        """
        groups = [list(group) for group in self.settings.get("reset_groups", [])]
        assigned = {reset for group in groups for reset in group}
        groups.extend([reset] for reset in dict.fromkeys(d.get("reset") for d in domains)
                      if reset is not None and reset not in assigned)
        return [[domain for domain in domains if domain.get("reset") in group] for group in groups]

    def proof_plans(self, config: dict):
        """Resolve native job inputs and render harnesses without EDA or persistence."""
        domains = self.settings.get("clock_domains", [{"name": "main", "clock": "clk_i",
                              "reset": "rst_ni", "reset_polarity": "active_low"}])
        banks = self.csr_banks()
        reset_environment = self.reset_environment(domains)
        formal_sources = sources(self.folder)
        template_root = Path(__file__).resolve().parents[4] / "templates/dv/rtl/formal"
        common = (self.project / "src/flexsoc/tasks/core/toolchain/toolchain.lock",
                  *template_root.glob("*.j2"), Path(__file__).resolve(),
                  Path(__file__).with_name("sby.py").resolve(), Path(__file__).with_name("config.py").resolve())
        metadata = {}
        for interface in self.interfaces():
            if self.request.scope == "csr" and (not banks or interface not in IP_INTERFACES):
                continue
            flist = Filelist(self.workspace, interface, project_root=self.project).inspect()
            if flist.status != "CLEAN":
                raise ValueError(f"{interface} filelist is {flist.status}; run fx flist --run --itf {interface}")
            lines = flist.native_lines
            rtl = tuple(Path(line) for line in lines if line and not line.startswith("+"))
            includes = tuple(dict.fromkeys(Path(line.removeprefix("+incdir+")) for line in lines
                                           if line.startswith("+incdir+")))
            if self.request.scope != "ip" and banks and interface in IP_INTERFACES:
                csr_record = self.evidence("design/rtl/csr/rtl")
                if (csr_record.state, csr_record.freshness, csr_record.integrity) != ("RECORDED", "CLEAN", "VERIFIED"):
                    raise ValueError("CSR RTL is not current; run fx csr --rtl")
            for target, block, target_kind in self.target_specs(rtl, formal_sources, banks if interface in IP_INTERFACES else {}, config):
                if not IDENT.fullmatch(target):
                    raise ValueError(f"invalid formal target: {target}")
                modes = [mode for mode in ("prove", "cover") if self.selected(interface, target, mode)]
                if self.request.mode == "bmc" and self.selected(interface, target, "bmc"):
                    modes = ["bmc"]
                if not modes:
                    continue
                group = config["ip_targets"].get(target, {})
                selected_sources = tuple(source for source in formal_sources if not group or
                                         source.relative_to(self.folder).as_posix() in group["sources"])
                if block is not None:
                    source = self.workspace / "design/rtl/csr" / f"{block}.hjson"
                    self.safe(source)
                    if block not in metadata:
                        metadata[block] = csr_metadata(self.project, source)
                    contract, parser_dependencies = metadata[block]
                    context = dict(target=target_kind, block=block, interface=interface,
                                   response_cycles=config["response_cycles"], **contract)
                    top, multiclock, extra = "flexsoc_csr_fpv", False, (source, *parser_dependencies)
                elif target == "csr_top":
                    # Bind to the actual generated top and observe both ends of each link.
                    top, multiclock, extra = flist.top, len(domains) > 1, ()
                    links = []
                    for label, bank in banks.items():
                        domain = next(d for d in domains if d["name"] == bank["domain"])
                        block_name = bank["block"]
                        if interface == "reg_iface":
                            req, rsp = "reg_req_i", "reg_rsp_o"
                            req_type, rsp_type = (f"{block_name}_reg_pkg::reg_req_t",
                                                  f"{block_name}_reg_pkg::reg_rsp_t")
                        elif interface == "tlul":
                            req, rsp = "tl_i", "tl_o"
                            req_type, rsp_type = "tlul_pkg::tl_h2d_t", "tlul_pkg::tl_d2h_t"
                        else:
                            req, rsp = "axi_lite_i", "axi_lite_o"
                            req_type, rsp_type = (f"{block_name}_axi_lite_pkg::axi_lite_req_t",
                                                  f"{block_name}_axi_lite_pkg::axi_lite_rsp_t")
                        links.append(dict(bank, label=label, clock=domain["clock"],
                            reset=("~" if domain["reset_polarity"] == "active_high" else "") + domain["reset"],
                            prefix=bank["prefix"] + "_" if bank["prefix"] else "",
                            req=req, rsp=rsp, req_type=req_type, rsp_type=rsp_type))
                    context = dict(target="csr_top", top=top, reset_environment=reset_environment,
                                   banks=links, default_environment=True)
                else:
                    # No custom SVA compiler. Unsupported syntax fails the actual frontend.
                    top = config["ip_top"] or flist.top
                    multiclock = len(domains) > 1
                    sv_sources = [source for source in selected_sources if source.suffix == ".sv"]
                    for source in sv_sources:
                        if any(c in str(source) for c in ('"', '\n', '\\')):
                            raise ValueError(f"unsafe formal source path: {source}")
                    context = dict(target="ip", top=top, reset_environment=reset_environment,
                                   default_environment=config["ip_top"] is None, formal_sources=sv_sources)
                    extra = selected_sources
                generated = templates.render("dv/rtl/formal/formal.sv.j2", **context)
                deps = tuple(dict.fromkeys((*common, *self.authored().values(), self.settings_path, flist.path,
                            flist.path.with_suffix(".f.json"), *rtl, *flist.includes, *extra)))
                # Only the selected proof contract contributes expected declarations.
                authored = ()
                if target_kind == "ip":
                    authored = tuple(dict.fromkeys((*selected_sources, *(source for source in rtl
                        if source.is_relative_to(self.workspace / "design/rtl/core")))))
                expected = inventory(generated, native_only=True)
                for source in authored:
                    labels = inventory(source.read_text(encoding="utf-8"),
                                       native_only=not source.is_relative_to(self.workspace / "design/rtl/core"))
                    if any(name in expected and expected[name] != kind for name, kind in labels.items()):
                        raise ValueError(f"conflicting formal property kinds: {source}")
                    expected.update(labels)
                job_includes = tuple(dict.fromkeys((*includes, *(p.parent for p in formal_sources)))) if target_kind == "ip" else includes
                proof_scope = {"csr_bank": "bank_transport", "csr_core": "register_core",
                               "csr_top": "top_connection", "ip": "ip_top"}[target_kind]
                for mode in modes:
                    yield (interface, target, proof_scope, mode, top, generated, expected,
                           authored, rtl, job_includes, deps, config, multiclock)

    def result(self) -> FormalResult:
        """Project selected recorded jobs into the public technical result."""
        records = self.inspect()
        return self.build_result(self.request.action, self.workspace, self.accepted(), records,
                                 "RECORDED" if records else "NOT_RUN", self.planned_targets())


class FormalTask(InternalTask[FormalResult]):
    """Own authored acceptance and explicit native proof execution."""

    def __init__(self, request: FormalRequest):
        """Bind the selected verification domain."""
        self.verification = FormalVerification(request)

    def setup(self) -> FormalResult:
        """Create only editable FORMAL configuration and source folders."""
        for name in SOURCE_DIRS:
            self.verification.safe(self.verification.folder / name)
            (self.verification.folder / name).mkdir(parents=True, exist_ok=True)
        self.verification.safe(self.verification.config)
        if not self.verification.config.exists() or self.verification.request.force:
            write_json(self.verification.config, DEFAULTS)
        return FormalResult("setup", self.verification.workspace, self.verification.accepted(), (), "SETUP")

    def validate(self) -> FormalResult:
        """Accept authored inputs explicitly, without launching the backend."""
        self.verification.safe(self.verification.config)
        read_config(self.verification.config)
        for path in sources(self.verification.folder):
            inventory(path.read_text(encoding="utf-8"), native_only=True)
        EvidenceStore(self.verification.workspace).publish("accept", STAGE + "/accepted", self.verification.authored())
        return FormalResult("validate", self.verification.workspace, self.verification.accepted(), (), "ACCEPTED")

    def run(self) -> FormalResult:
        """Dispatch the one lifecycle action selected by the public request."""
        action = self.verification.request.action
        if action == "setup":
            return self.setup()
        if action == "validate":
            return self.validate()
        if action in ("summary", "show"):
            return self.verification.result()
        if action != "run":
            raise ValueError(f"unknown formal action: {action}")
        if self.verification.accepted() != "CLEAN":
            raise ValueError("formal inputs are not accepted/current; run fx formal --validate")
        config = read_config(self.verification.config)
        records = self.execute_proofs(config)
        if not records:
            raise ValueError("no matching formal targets")
        complete = all(record["complete"] for record in records)
        return self.verification.build_result(action, self.verification.workspace, self.verification.accepted(), records,
                            "COMPLETED" if complete else "INCONCLUSIVE",
                            tuple(sorted({(r["interface"], r["target"]) for r in records})))

    def execute_proofs(self, config: dict) -> list[dict]:
        """Execute the same technical plans used by read-only verification."""
        return [self.attempt(*plan) for plan in self.verification.proof_plans(config)]

    def attempt(self, interface, target, proof_scope, mode, top, generated, expected, authored, rtl, includes,
                dependencies, config, multiclock) -> dict:
        """Persist one immutable attempt and publish its latest sealed result."""
        parent = self.verification.folder / "results" / interface / target / mode
        self.verification.safe(parent)
        directory = parent / "runs" / uuid.uuid4().hex
        directory.mkdir(parents=True, exist_ok=False)
        generated_file = directory / "formal.sv"
        generated_file.write_text(generated, encoding="utf-8")
        obligation_sources = (generated_file, *authored)
        fingerprints = {str(path): digest(path) for path in dependencies}
        group = config["ip_targets"].get(target, {})
        depth = (self.verification.request.depth or (group.get("cover_depth") if mode == "cover" else None)
                 or group.get("depth", config["depth"]))
        timeout = self.verification.request.timeout or group.get("timeout_s", config["timeout_s"])
        engine = proof_engine(interface, proof_scope, mode)
        harness_sha256 = digest(generated_file)
        kind = "COVER" if mode == "cover" else "ASSERT"
        try:
            record = run_job(directory, top, (*rtl, generated_file), includes, expected,
                             mode, depth, timeout, multiclock,
                             self.verification.project / "src/flexsoc/tasks/core/toolchain/toolchain.lock",
                             self.verification.request.allow_unpinned,
                             obligation_sources=obligation_sources, engine=engine)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            (directory / "diagnostic.txt").write_text(str(exc) + "\n", encoding="utf-8")
            record = {"native_status": "ERROR", "diagnostic": str(exc), "diagnostic_code": "EXECUTION_ERROR",
                      "engine_started": False, "requested_depth": depth,
                      "timeout_s": timeout, "properties": [dict(declaration, kind=kind, status="NOT_RUN")
                        for declaration in missing_declarations([], expected, kind, {})]}
        properties = record["properties"]
        complete = bool(properties) and record["native_status"] == "PASS" and not record.get("diagnostic_code") and all(
            p["status"] == ("COVERED" if mode == "cover" else "PROVEN") or
            (mode == "bmc" and p.get("bounded_status") == "PASS") for p in properties)
        record.update(interface=interface, target=target, mode=mode, complete=complete,
                      dependencies=fingerprints, harness_sha256=harness_sha256, directory=str(directory), evidence="CLEAN",
                      proof_scope=proof_scope)
        # A concurrent change cannot be published as a current proof.
        if (not generated_file.is_file() or digest(generated_file) != harness_sha256 or
                self.verification.accepted() != "CLEAN" or any(not Path(p).is_file() or digest(Path(p)) != sha
                                             for p, sha in fingerprints.items()) or any(
                not Path(tool["path"]).is_file() or digest(Path(tool["path"])) != tool["sha256"]
                for tool in record.get("tools", {}).values())):
            record.update(complete=False, evidence="STALE", diagnostic="source changed during proof")
        write_json(directory / "result.json", record)
        write_json(parent / "summary.json", record)
        outputs = self.verification.local((parent / "summary.json", *(p for p in directory.rglob("*") if p.is_file())))
        EvidenceStore(self.verification.workspace).publish("record", f"{STAGE}/{interface}/{target}/{mode}",
                      self.verification.authored() | self.verification.local(dependencies), outputs)
        return record
