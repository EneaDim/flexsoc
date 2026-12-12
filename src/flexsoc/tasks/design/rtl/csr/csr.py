"""Own HJSON register specifications and explicit RegGen collateral production."""
from __future__ import annotations

import importlib
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from flexsoc.tasks.config.context import Workspace, repository_root
from flexsoc.executors.process import ExecutionContext
from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.core.evidence.store import EvidenceStore
from .banks import RegisterBanks
from flexsoc.templates.engine import templates


@dataclass(frozen=True, slots=True)
class CSRRequest:
    """Describe one CSR operation in the selected run."""

    action: str = "summary"
    run_dir: Path | None = None
    force: bool = False
    project_root: Path | None = None


@dataclass(frozen=True, slots=True)
class CSRResult:
    """Report authored sources, generated collateral and recorded Evidence."""

    status: str
    run_dir: Path
    sources: tuple[Path, ...]
    outputs: tuple[Path, ...]
    freshness: str
    integrity: str
    evidence: Path
    action: str
    generations: dict[str, dict[str, str]]
    diagnostics: tuple[str, ...] = ()


class CSRTask(InternalTask[CSRResult]):
    """Keep register specifications separate from RegGen's derived artifacts."""

    def __init__(self, request: CSRRequest):
        """Resolve the selected run without modifying files."""
        self.request = request
        self.run_dir = Workspace(request.run_dir).root
        self.banks = RegisterBanks(self.run_dir)
        self.directory = self.banks.directory

    def run(self) -> CSRResult:
        """Setup, accept, generate, or inspect CSR files in a visible flow."""
        action = self.request.action
        if action == "setup":
            return self.setup()
        elif action in ("validate", "rtl", "sw", "doc", "export", "py"):
            sources = self.banks.sources()
            if not sources:
                return self.result("MISSING" if action == "validate" else "NOT_RUN",
                                   ("no HJSON sources; use fx csr --setup",))
            try:
                self.banks.check_banks()
                widths = self.banks.validate_sources(sources)
                if action in ("sw", "py") and any(width != 32 for width in widths):
                    raise ValueError("generated C and Python drivers support 32-bit registers only")
            except ImportError as exc:
                return self.result("NOT_RUN", (str(exc),))
            except ValueError as exc:
                return self.result("INVALID", (str(exc),))
            if action == "validate":
                EvidenceStore(self.run_dir).publish("accept", "design/rtl/csr", self.banks.inputs())
                status = "VALIDATED"
            else:
                try:
                    self.generate(action, sources)
                except (FileNotFoundError, ImportError) as exc:
                    return self.result("NOT_RUN", (str(exc),))
                except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
                    return self.result("FAILED", (str(exc),))
                status = "GENERATED"
        elif action in ("summary", "show"):
            status = "READ"
        else:
            raise ValueError(f"unsupported CSR operation: {action}")
        return self.result(status)

    def setup(self) -> CSRResult:
        """Create only missing or explicitly replaced register-bank sources."""
        existing = self.banks.sources()
        settings = EvidenceStore.read_json(Workspace(self.run_dir).metadata / "settings.json")
        sources = self.banks.expected() if "csr_banks" in settings else (existing or self.banks.expected())
        if any(p.is_symlink() for p in sources) or self.directory.is_symlink():
            raise ValueError("unsafe CSR scaffold path")
        changed = False
        for path in sources:
            template = "design/rtl/csr/registers.hjson.j2"
            if path.exists() and not self.request.force:
                continue
            self.directory.mkdir(parents=True, exist_ok=True)
            content = templates.render(template, block=path.stem)
            self.write(path, content.encode("utf-8"))
            changed = True
        return self.result("CREATED" if changed else "PRESERVED")

    def generate(self, action: str, sources: tuple[Path, ...]) -> None:
        """Generate every bank into staging before replacing owned collateral."""
        root = repository_root(self.request.project_root)
        tool = root / "vendor" / "opentitan_reggen" / "util" / "regtool.py"
        if tool.is_symlink() or not tool.is_file():
            raise FileNotFoundError(f"vendored RegGen is missing: {tool}; run fx vendor")
        destination = self.directory / ("rdl" if action == "export" else action)
        if destination.is_symlink():
            raise ValueError(f"unsafe CSR output directory: {destination}")
        previous = EvidenceStore(self.run_dir).inspect_one(f"design/rtl/csr/{action}")
        previous_outputs = set()
        if previous.integrity == "VERIFIED" and previous.state == "RECORDED":
            previous_outputs = {self.run_dir / name for name in previous.outputs}
            if any(path.parent != destination or path.is_symlink() for path in previous_outputs):
                raise ValueError("unsafe recorded CSR output")
        if not self.request.force and any(path.exists() for path in previous_outputs):
            raise FileExistsError("CSR outputs already exist; use --force")
        if any(path.exists() and not path.is_file() for path in previous_outputs):
            raise ValueError("recorded CSR output is not a regular file")
        if action == "sw" and destination.is_dir():
            existing = set(destination.iterdir())
            if existing and (not self.request.force or not existing <= previous_outputs):
                raise ValueError("CSR software outputs exist; --force replaces only recorded files")
        destination.mkdir(parents=True, exist_ok=True)
        outputs: list[Path] = []
        with tempfile.TemporaryDirectory(prefix=".csr-", dir=destination) as scratch_dir:
            scratch = Path(scratch_dir)
            if action == "py":
                obsolete = destination / f"{self.banks.name()}_csr.py"
                if obsolete.exists() or obsolete.is_symlink():
                    raise ValueError(
                        f"obsolete CSR Python driver found: {obsolete}; "
                        "use a fresh workspace for the single-file CSR layout"
                    )
                targets = [destination / f"{self.banks.name()}_regmap.py"]
                if any(target.is_symlink() or (target.exists() and not self.request.force)
                       for target in targets):
                    raise FileExistsError(f"CSR Python output exists; use --force: {targets[0]}")
                self.python_sources(scratch, root, sources)
                outputs.extend(targets)
            for source in (() if action == "py" else sources):
                if action == "rtl":
                    targets = [destination / f"{source.stem}_reg_pkg.sv", destination / f"{source.stem}_reg_core.sv"]
                    arguments = ["-r", "--outdir", str(scratch), str(source)]
                else:
                    suffix = {"sw": "_regs.h", "doc": ".md", "export": ".rdl"}[action]
                    targets = [destination / f"{source.stem}{suffix}"]
                    arguments = [{"sw": "--cdefines", "doc": "-d", "export": "--systemrdl"}[action],
                                 "--outfile", str(scratch / targets[0].name), str(source)]
                if any(target.is_symlink() or (target.exists() and not self.request.force) for target in targets):
                    raise FileExistsError(f"CSR output already exists; use --force: {targets[0]}")
                process = ExecutionContext.current().processes.run([sys.executable, str(tool), *arguments], cwd=root,
                                         capture_output=True, text=True, timeout=120, check=False)
                if process.returncode:
                    raise RuntimeError(f"RegGen {action} failed for {source.name}: {process.stderr.strip() or process.stdout.strip()}")
                for target in targets:
                    generated = scratch / target.name
                    if generated.is_symlink() or not generated.is_file():
                        raise RuntimeError(f"RegGen did not create expected output: {target.name}")
                    outputs.append(target)
            if action == "sw":
                for source in sources:
                    for path in self.driver_sources(scratch, source.stem):
                        target = destination / path.name
                        if target.is_symlink() or (target.exists() and not self.request.force):
                            raise FileExistsError(f"CSR driver already exists; use --force: {target}")
                        outputs.append(target)
            # Publish only after every bank and driver artifact has been produced.
            for target in outputs:
                generated = scratch / target.name
                if target.is_symlink() or (target.exists() and not self.request.force):
                    raise FileExistsError(f"CSR output exists or is unsafe: {target}")
                if target.exists() and target not in previous_outputs:
                    raise ValueError(f"refusing to overwrite unrecorded CSR output: {target}")
                if not generated.is_file() or generated.is_symlink():
                    raise RuntimeError(f"missing staged CSR output: {generated.name}")
            for target in outputs:
                self.write(target, (scratch / target.name).read_bytes())
            for obsolete in previous_outputs - set(outputs):
                obsolete.unlink(missing_ok=True)
        inputs = self.banks.inputs()
        if action == "py":
            config = Workspace(self.run_dir).metadata / "settings.json"
            inputs = inputs | {config.relative_to(self.run_dir).as_posix(): config}
        EvidenceStore(self.run_dir).publish(
            "record", f"design/rtl/csr/{action}", inputs,
            {p.relative_to(self.run_dir).as_posix(): p for p in outputs})

    def python_sources(self, scratch: Path, root: Path, sources: tuple[Path, ...]) -> None:
        """Generate register metadata from the actual vendored RegGen parser."""
        vendor = root / "vendor/opentitan_reggen/util"
        if vendor.is_symlink() or not (vendor / "reggen/ip_block.py").is_file():
            raise FileNotFoundError("vendored RegGen parser is unavailable")
        sys.path.insert(0, str(vendor))
        try:
            parser = importlib.import_module("reggen.ip_block")
            if Path(parser.__file__).resolve() != (vendor / "reggen/ip_block.py").resolve():
                raise RuntimeError("RegGen parser does not belong to the selected vendor")
            blocks = [(source, parser.IpBlock.from_path(str(source), [])) for source in sources]
        finally:
            sys.path.remove(str(vendor))
        name = self.banks.name()
        domains = []
        settings = EvidenceStore.read_json(Workspace(self.run_dir).metadata / "settings.json")
        bank_bindings = settings.get("csr_banks")
        if bank_bindings is not None and {source.stem for source, _ in blocks} != {bank["block"] for bank in bank_bindings.values()}:
            raise ValueError("configured CSR banks disagree with authored HJSON")
        seen = set()
        for source, block in blocks:
            if bank_bindings is not None:
                domain = next(label for label, bank in bank_bindings.items() if bank["block"] == source.stem)
            elif len(blocks) == 1:
                domain = next((item["name"] for item in settings.get("clock_domains", ())), "main")
            else:
                raise ValueError("declare csr_banks in Config for multiple register maps")
            registers = []
            for register_block in block.reg_blocks.values():
                for register in register_block.flat_regs:
                    reg_name = str(register.name).upper()
                    if (domain, reg_name) in seen:
                        raise ValueError(f"duplicate register {domain}.{reg_name}")
                    seen.add((domain, reg_name))
                    registers.append({
                        "name": reg_name, "offset": int(register.offset),
                        "reset": int(register.resval), "mask": int(register.resmask),
                        "fields": [{"name": str(field.name).upper(),
                                    "lsb": int(field.bits.lsb), "msb": int(field.bits.msb),
                                    "swaccess": str(field.swaccess.key).lower(),
                                    "hwaccess": str(field.hwaccess.key).lower(),
                                    "reset": field.resval if isinstance(field.resval, int) else None}
                                   for field in register.fields],
                    })
            domains.append({"name": domain, "registers": registers})
        if not seen:
            raise ValueError("no registers in accepted HJSON")
        metadata = templates.render(
            "design/rtl/csr/regmap.py.j2", top=name, top_repr=repr(name),
            source_names=", ".join(source.name for source in sources),
            primary_domain_repr=repr(domains[0]["name"]),
            readable_repr=repr(("rc", "ro", "rw", "rw0c", "rw1c", "rw1s")),
            writable_repr=repr(("r0w1c", "rw", "rw0c", "rw1c", "rw1s", "wo")),
            domains=domains)
        (scratch / f"{name}_regmap.py").write_text(metadata, encoding="utf-8")

    def driver_sources(self, scratch: Path, bank: str) -> tuple[Path, ...]:
        """Render one IP-relative C driver pair for an accepted register bank."""
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", bank):
            raise ValueError(f"invalid C driver bank name: {bank!r}")
        header, source = scratch / f"{bank}.h", scratch / f"{bank}.c"
        for path, template in ((header, "driver_header.h.j2"), (source, "driver_generic.c.j2")):
            path.write_text(templates.render(f"design/rtl/csr/{template}",
                                             bank=bank, guard=f"{bank.upper()}_DRIVER_H"),
                            encoding="utf-8")
        return header, source

    def write(self, destination: Path, data: bytes) -> None:
        """Atomically replace one owned file after rejecting symlink destinations."""
        if any(path.is_symlink() for path in (destination, *destination.parents)):
            raise ValueError(f"unsafe CSR destination: {destination}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".csr-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
        try:
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)

    def result(self, status: str, diagnostics: tuple[str, ...] = ()) -> CSRResult:
        """Return current source and generated files plus acceptance Evidence."""
        evidence = EvidenceStore(self.run_dir).inspect_one("design/rtl/csr")
        outputs: list[Path] = []
        for folder in ("rtl", "sw", "doc", "rdl", "py"):
            directory = self.directory / folder
            if directory.is_dir() and not directory.is_symlink():
                outputs.extend(p for p in directory.iterdir() if p.is_file() and not p.is_symlink())
        generations: dict[str, dict[str, str]] = {}
        for action in ("rtl", "sw", "doc", "export", "py"):
            record = EvidenceStore(self.run_dir).inspect_one(f"design/rtl/csr/{action}")
            generations[action] = {"record": record.state, "freshness": record.freshness,
                                   "integrity": record.integrity}
        return CSRResult(status, self.run_dir, self.banks.sources(), tuple(sorted(outputs)),
                         evidence.freshness, evidence.integrity, evidence.record, self.request.action,
                         generations, diagnostics)
